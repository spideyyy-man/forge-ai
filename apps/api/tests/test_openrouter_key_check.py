"""OpenRouter's model list is public, so the key test must use an endpoint that checks the key."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

import app.api.providers as providers_mod


@pytest.mark.asyncio
@pytest.mark.parametrize("status, ok", [(200, True), (401, False)])
async def test_openrouter_test_validates_the_key(monkeypatch, status, ok):
    seen = []

    def handler(request):
        seen.append(request.url.path)
        return httpx.Response(status, json={"data": {}})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(providers_mod.httpx, "AsyncClient",
                        lambda **kw: real_client(transport=httpx.MockTransport(handler)))
    provider = SimpleNamespace(encrypted_api_key=None, provider_type="OPENROUTER", base_url=None,
                               is_validated=False, last_validated_at=None)
    db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(scalar_one_or_none=lambda: provider)),
                         commit=AsyncMock())

    result = await providers_mod.test_provider("id", current_user=SimpleNamespace(id="u"), db=db)

    assert seen == ["/api/v1/key"]
    assert result.success is ok and provider.is_validated is ok
