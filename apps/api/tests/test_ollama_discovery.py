import pytest

from app.providers import discovery


@pytest.mark.asyncio
async def test_ollama_discovery_uses_tags_endpoint_and_parses_installed_models(monkeypatch):
    calls = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"models": [{"name": "qwen3.5:2b-q4_K_M"}, {"name": "jarvis-model:latest"}]}

    class FakeClient:
        def __init__(self, **kwargs):
            calls["client_kwargs"] = kwargs

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url, **kwargs):
            calls["url"] = url
            calls["request_kwargs"] = kwargs
            return FakeResponse()

    monkeypatch.setattr(discovery.httpx, "AsyncClient", FakeClient)
    discovery._CACHE.clear()

    models = await discovery.discover_models(
        "OLLAMA", "", "http://127.0.0.1:11434"
    )

    assert calls["url"] == "http://127.0.0.1:11434/api/tags"
    assert calls["client_kwargs"]["trust_env"] is False
    assert [model["model_id"] for model in models] == [
        "qwen3.5:2b-q4_K_M",
        "jarvis-model:latest",
    ]
    assert all(model["provider"] == "OLLAMA" for model in models)
    assert all(model["api_base"] == "http://127.0.0.1:11434" for model in models)
