"""First-class Dahl provider setup and validation tests without a live network call."""

import uuid
from types import SimpleNamespace

import httpx
import pytest

from app.api import providers as providers_mod
from app.core.security import decrypt_api_key
from app.schemas.provider import ProviderCreate


class _FakeResult:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value


class _FakeDB:
    def __init__(self):
        self.provider = None
        self.commits = 0

    def add(self, value):
        if getattr(value, "id", None) is None:
            value.id = uuid.uuid4()
        self.provider = value

    async def commit(self):
        self.commits += 1

    async def refresh(self, value):
        return None

    async def execute(self, _statement):
        return _FakeResult(self.provider)


@pytest.mark.asyncio
async def test_dahl_provider_defaults_endpoint_encrypts_key_and_validates_live_model_list(monkeypatch):
    import socket
    from app.providers import url_security

    monkeypatch.setattr(
        url_security.socket,
        "getaddrinfo",
        lambda host, port, family, socktype: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))
        ],
    )
    user = SimpleNamespace(id=uuid.uuid4())
    secret_key = "dahl-test-secret-123456789"
    db = _FakeDB()

    provider = await providers_mod.create_provider(
        ProviderCreate(
            provider_type="DAHL",
            display_name="Dahl Inference",
            api_key=secret_key,
        ),
        current_user=user,
        db=db,
    )

    assert provider.provider_type == "DAHL"
    assert provider.base_url == "https://inference.dahl.global/v1"
    assert provider.encrypted_api_key != secret_key
    assert decrypt_api_key(provider.encrypted_api_key) == secret_key

    calls = {}

    class _DahlClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url, headers=None):
            calls["url"] = url
            calls["headers"] = headers
            request = httpx.Request("GET", url)
            return httpx.Response(
                200,
                request=request,
                json={"data": [
                    {"id": "MiniMaxAI/MiniMax-M2.7"},
                    {"id": "deepseek-ai/DeepSeek-V4-Flash-0731"},
                    {"id": "zai-org/GLM-5.3-Flash"},
                ]},
            )

    monkeypatch.setattr(providers_mod.httpx, "AsyncClient", _DahlClient)
    tested = await providers_mod.test_provider(
        provider_id=provider.id,
        current_user=user,
        db=db,
    )

    assert tested.success is True
    assert tested.models_found == 3
    assert calls["url"] == "https://inference.dahl.global/v1/models"
    assert calls["headers"]["Authorization"] == f"Bearer {secret_key}"
    assert provider.is_validated is True
    assert db.commits == 2
