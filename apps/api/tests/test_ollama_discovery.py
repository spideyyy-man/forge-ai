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
    assert calls["client_kwargs"]["follow_redirects"] is False
    assert [model["model_id"] for model in models] == [
        "qwen3.5:2b-q4_K_M",
        "jarvis-model:latest",
    ]
    assert all(model["provider"] == "OLLAMA" for model in models)
    assert all(model["api_base"] == "http://127.0.0.1:11434" for model in models)


@pytest.mark.asyncio
async def test_dahl_discovery_uses_live_catalog_and_exact_litellm_model_ids(monkeypatch):
    import socket
    from app.providers import url_security

    monkeypatch.setattr(
        url_security.socket,
        "getaddrinfo",
        lambda host, port, family, socktype: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))
        ],
    )
    calls = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"data": [
                {"id": "MiniMaxAI/MiniMax-M2.7"},
                {"id": "deepseek-ai/DeepSeek-V4-Flash-0731"},
                {"id": "zai-org/GLM-5.3-Flash"},
            ]}

    class FakeClient:
        def __init__(self, **kwargs):
            calls["client_kwargs"] = kwargs

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url, headers=None):
            calls["url"] = url
            calls["headers"] = headers
            return FakeResponse()

    monkeypatch.setattr(discovery.httpx, "AsyncClient", FakeClient)
    discovery._CACHE.clear()
    models = await discovery.discover_models("DAHL", "dahl-test-secret", "https://inference.dahl.global/v1")

    assert calls["url"] == "https://inference.dahl.global/v1/models"
    assert calls["headers"]["Authorization"] == "Bearer dahl-test-secret"
    assert [model["model_id"] for model in models] == [
        "MiniMaxAI/MiniMax-M2.7",
        "deepseek-ai/DeepSeek-V4-Flash-0731",
        "zai-org/GLM-5.3-Flash",
    ]
    assert [model["litellm_id"] for model in models] == [
        "openai/MiniMaxAI/MiniMax-M2.7",
        "openai/deepseek-ai/DeepSeek-V4-Flash-0731",
        "openai/zai-org/GLM-5.3-Flash",
    ]
    assert all(model["provider"] == "DAHL" for model in models)
    assert all(model["api_base"] == "https://inference.dahl.global/v1" for model in models)
    assert [model["context_window"] for model in models] == [180000, 400000, 400000]
    assert all(model["supports_tools"] and model["supports_streaming"] for model in models)
    assert all(model["supports_vision"] is False for model in models)

    from app.providers.router import assemble_candidates
    candidates = assemble_candidates(
        {"DAHL"},
        {"DAHL": {model["model_id"] for model in models}},
        {"DAHL"},
        models,
    )
    assert len(candidates) == 3
    by_id = {c["model_id"]: c for c in candidates}
    assert by_id["MiniMaxAI/MiniMax-M2.7"]["context_window"] == 180000
    assert all(c["supports_tools"] for c in candidates)
    assert all(c["api_base"] == "https://inference.dahl.global/v1" for c in candidates)
