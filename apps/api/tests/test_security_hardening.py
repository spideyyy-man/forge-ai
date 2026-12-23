"""Security regressions: unsafe defaults, input validation, host-level features, secret leakage."""
from types import SimpleNamespace

import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.main as main_mod
from app.core.config import DEFAULT_DEV_SECRET_KEY, Settings, settings
from app.core.database import Base, get_db
from app.privacy.engine import PrivacyEngine

STRONG = "x9K2mP7vQ4wR8zT1nB5cL0jF3hG6yD9sA2eU4iO7pW"


@pytest_asyncio.fixture
async def client():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async def _db():
        async with factory() as session:
            yield session

    main_mod.app.dependency_overrides[get_db] = _db
    async with AsyncClient(transport=ASGITransport(app=main_mod.app), base_url="http://test") as ac:
        yield ac
    main_mod.app.dependency_overrides.pop(get_db, None)
    await engine.dispose()


async def _auth(client, name="sec"):
    body = {"email": f"{name}@example.com", "username": name, "password": "TestPassword123!"}
    await client.post("/api/auth/register", json=body)
    res = await client.post("/api/auth/login", json=body)
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest.mark.asyncio
async def test_closed_registration_allows_only_the_first_account(client, monkeypatch):
    monkeypatch.setattr(settings, "ALLOW_REGISTRATION", False)
    body = lambda n: {"email": f"{n}@example.com", "username": n, "password": "TestPassword123!"}
    assert (await client.post("/api/auth/register", json=body("owner"))).status_code == 201
    assert (await client.post("/api/auth/register", json=body("stranger"))).status_code == 403


def test_debug_off_rejects_default_secret_even_in_default_environment():
    with pytest.raises(ValueError, match="Insecure SECRET_KEY"):
        Settings(_env_file=None, ENVIRONMENT="development", DEBUG=False, SECRET_KEY=DEFAULT_DEV_SECRET_KEY)


def test_production_rejects_wildcard_cors():
    with pytest.raises(ValueError, match="CORS"):
        Settings(_env_file=None, ENVIRONMENT="production", DEBUG=False, SECRET_KEY=STRONG, CORS_ORIGINS=["*"])


def test_comma_separated_cors_origins_from_env(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "http://a.test,http://b.test")
    assert Settings(_env_file=None).CORS_ORIGINS == ["http://a.test", "http://b.test"]


@pytest.mark.parametrize("secret", [
    "sk-proj-abcDEF123_456-ghiJKL789mnoPQR",
    "sk-ant-api03-abcDEF123_456-ghiJKL789mnoPQR",
    "gsk_abcdefghijklmnopqrstuvwxyz0123456789",
    "github_pat_11ABCDEFG0abcdefghij_klmnopqrstuvwxyz",
    "AKIAIOSFODNN7EXAMPLE",
    "forge_dev_abcdefghijklmnopqrstuvwxyz0123456789",
    "-----BEGIN RSA PRIVATE KEY-----\nMIIEpAIBAAKCAQEA0\n-----END RSA PRIVATE KEY-----",
])
def test_redacts_modern_secret_formats(secret):
    assert secret not in PrivacyEngine.redact_secrets(f"value {secret} end")


def test_redaction_leaves_ordinary_words():
    text = "a risk-assessment-of-the-whole-system"
    assert PrivacyEngine.redact_secrets(text) == text


@pytest.mark.asyncio
async def test_gemini_discovery_key_not_in_url(monkeypatch):
    from app.providers import discovery

    seen = []
    real = httpx.AsyncClient

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"models": []})

    monkeypatch.setattr(discovery.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(handler)))
    discovery._CACHE.clear()
    await discovery.discover_models("GOOGLE", "AIza-secret-key-value")
    assert "AIza-secret-key-value" not in str(seen[0].url)
    assert seen[0].headers["x-goog-api-key"] == "AIza-secret-key-value"


@pytest.mark.asyncio
@pytest.mark.parametrize("ptype", ["GOOGLE", "ANTHROPIC"])
async def test_discovery_rejects_private_base_url_for_every_provider(ptype):
    from fastapi import HTTPException
    from app.providers import discovery

    discovery._CACHE.clear()
    with pytest.raises(HTTPException):
        await discovery.discover_models(ptype, "k", "https://169.254.169.254/latest")


@pytest.mark.asyncio
async def test_invalid_enum_inputs_are_rejected_not_persisted(client, tmp_path):
    h = await _auth(client)
    bad = await client.post("/api/devices/register", headers=h, json={"name": "d", "device_type": "TOASTER"})
    assert bad.status_code == 422
    dev = (await client.post("/api/devices/register", headers=h, json={"name": "d"})).json()
    ws = (await client.post("/api/workspaces/", headers=h,
                            json={"device_id": dev["id"], "name": "w", "root_path": str(tmp_path)})).json()
    base = {"workspace_id": ws["id"], "name": "p", "root_path": str(tmp_path)}
    assert (await client.post("/api/projects/", headers=h, json={**base, "privacy_mode": "localonly"})).status_code == 422
    proj = (await client.post("/api/projects/", headers=h, json={**base, "privacy_mode": "local_only"}))
    assert proj.status_code == 201 and proj.json()["privacy_mode"] == "LOCAL_ONLY"
    patch = await client.patch(f"/api/projects/{proj.json()['id']}", headers=h, json={"privacy_mode": "nope"})
    assert patch.status_code == 422


@pytest.mark.asyncio
async def test_size_and_pagination_limits(client):
    h = await _auth(client)
    conv = (await client.post("/api/conversations/", headers=h, json={})).json()
    huge = await client.post(f"/api/conversations/{conv['id']}/messages", headers=h,
                             json={"content": "a" * 200_001, "execution_mode": "CHAT"})
    assert huge.status_code == 422
    for url in ("/api/conversations/?limit=-1", "/api/conversations/?limit=100000",
                "/api/tasks/?offset=-1", f"/api/conversations/{conv['id']}/messages?limit=100000"):
        assert (await client.get(url, headers=h)).status_code == 422, url


@pytest.mark.asyncio
async def test_non_ascii_pairing_code_is_not_a_500(client):
    h = await _auth(client)
    dev = (await client.post("/api/devices/register", headers=h, json={"name": "d"})).json()
    res = await client.post("/api/devices/pair", json={"device_id": dev["id"], "pairing_code": "ééééééé"})
    assert res.status_code == 404


@pytest.mark.asyncio
async def test_hardened_mode_blocks_host_skill_operations(client, monkeypatch):
    h = await _auth(client)
    monkeypatch.setattr(settings, "DEBUG", False)
    for url, body in (
        ("/api/v1/skills/import", {"source_location": "C:/nope"}),
        ("/v1/discovery/scan", {}),
        ("/api/v1/security/scan", {"package_path": "C:/nope"}),
        ("/api/v1/installations/apply", {"skill_id": "x", "agent_ids": ["claude"]}),
    ):
        res = await client.post(url, headers=h, json=body)
        assert res.status_code == 403, (url, res.status_code)


@pytest.mark.asyncio
async def test_hardened_mode_disables_host_shared_memory(monkeypatch):
    from app.memory.jarvis_bridge import JarvisBridge

    calls = []
    bridge = JarvisBridge(token="t", transport=httpx.MockTransport(
        lambda r: calls.append(r) or httpx.Response(200, json={})))
    monkeypatch.setattr(settings, "DEBUG", False)
    assert await bridge.get_context("proj", "q") == ""
    assert not calls
