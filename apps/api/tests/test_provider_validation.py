"""Tests for BYOK provider validation, Ollama keyless setup, and error secret redaction."""

import asyncio
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.providers as providers_mod
import app.core.database as db_mod
import app.main as main_mod
from app.core.database import Base, get_db
from app.core.security import create_access_token, hash_password
from app.models.provider import ModelEntry, ProviderAccount, ProviderType
from app.models.user import User


@pytest.fixture
def provider_env(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init())
    monkeypatch.setattr(db_mod, "AsyncSessionLocal", session_factory)

    async def _override_get_db():
        async with session_factory() as session:
            yield session

    main_mod.app.dependency_overrides[get_db] = _override_get_db

    user = User(
        id=uuid.uuid4(),
        email="prov@test.local",
        username="prov_user",
        hashed_password=hash_password("strongpass123"),
        is_active=True,
        is_verified=True,
    )

    async def _seed():
        async with session_factory() as db:
            db.add(user)
            await db.commit()

    asyncio.run(_seed())

    yield {
        "user": user,
        "headers": {"Authorization": f"Bearer {create_access_token(subject=str(user.id))}"},
        "session_factory": session_factory,
    }

    main_mod.app.dependency_overrides.pop(get_db, None)
    asyncio.run(engine.dispose())


def test_ollama_allowed_without_key_and_cloud_requires_key(provider_env):
    client = TestClient(main_mod.app)
    headers = provider_env["headers"]

    # Cloud provider without API key -> 422
    r_bad = client.post(
        "/api/providers/",
        json={"provider_type": "OPENAI", "display_name": "OpenAI"},
        headers=headers,
    )
    assert r_bad.status_code == 422

    # Local Ollama without API key -> 201 with default base_url
    r_ollama = client.post(
        "/api/providers/",
        json={"provider_type": "OLLAMA", "display_name": "Ollama (Local)"},
        headers=headers,
    )
    assert r_ollama.status_code == 201
    body = r_ollama.json()
    assert body["base_url"] == "http://localhost:11434"
    assert "encrypted_api_key" not in body
    assert "api_key" not in body


def test_provider_model_catalog_is_scoped_to_provider_owner(provider_env):
    bob = User(
        id=uuid.uuid4(),
        email="other-provider@test.local",
        username="other_provider",
        hashed_password=hash_password("strongpass123"),
        is_active=True,
        is_verified=True,
    )
    foreign_provider = ProviderAccount(
        user_id=bob.id,
        provider_type=ProviderType.OPENAI,
        display_name="Bob's private provider",
    )
    foreign_model = ModelEntry(
        provider=foreign_provider,
        model_id_str="private-model",
        display_name="Private model",
    )

    async def _seed_foreign_provider():
        async with provider_env["session_factory"]() as db:
            db.add_all([bob, foreign_provider, foreign_model])
            await db.commit()

    asyncio.run(_seed_foreign_provider())

    response = TestClient(main_mod.app).get(
        f"/api/providers/{foreign_provider.id}/models",
        headers=provider_env["headers"],
    )
    assert response.status_code == 404


def test_provider_validation_persists_state_and_never_leaks_secret(provider_env, monkeypatch):
    client = TestClient(main_mod.app)
    headers = provider_env["headers"]
    secret_key = "AIzaSy-SUPER-SECRET-TEST-KEY-987654321"

    created = client.post(
        "/api/providers/",
        json={"provider_type": "GOOGLE", "display_name": "Google Gemini", "api_key": secret_key},
        headers=headers,
    )
    assert created.status_code == 201
    pid = created.json()["id"]
    assert secret_key not in created.text

    # 1. Successful validation persists is_validated=True and last_validated_at
    class _OkClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def get(self, url, headers=None):
            assert secret_key not in url  # Key must be sent in header, never URL
            assert headers and headers.get("x-goog-api-key") == secret_key
            req = httpx.Request("GET", url)
            return httpx.Response(200, request=req, json={"models": [{"name": "gemini-2.5-flash"}]})

    monkeypatch.setattr(providers_mod.httpx, "AsyncClient", _OkClient)
    res_ok = client.post(f"/api/providers/{pid}/test", headers=headers)
    assert res_ok.status_code == 200
    assert res_ok.json()["success"] is True
    assert res_ok.json()["models_found"] == 1

    fetched = client.get(f"/api/providers/{pid}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["is_validated"] is True
    assert fetched.json()["last_validated_at"] is not None

    # 2. Failed validation redacts any secret and flips is_validated=False
    class _FailClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def get(self, url, headers=None):
            raise RuntimeError(f"Upstream rejected key={secret_key} Bearer {secret_key}")

    monkeypatch.setattr(providers_mod.httpx, "AsyncClient", _FailClient)
    res_fail = client.post(f"/api/providers/{pid}/test", headers=headers)
    assert res_fail.status_code == 200
    fail_body = res_fail.json()
    assert fail_body["success"] is False
    assert secret_key not in (fail_body.get("error") or "")

    fetched_after = client.get(f"/api/providers/{pid}", headers=headers)
    assert fetched_after.json()["is_validated"] is False
