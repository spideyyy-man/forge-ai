"""Phase 2 tests: Local-Only streaming, provider allowlists, preferred model, fallback reporting, and secret redaction."""

import pytest

import app.providers.router as router_mod
from app.providers.registry import ModelCapability
from app.providers.router import ModelRouter, RouterPolicy


def _cloud_and_local_candidates():
    return [
        ModelCapability(model_id="gpt-4o", provider="OPENAI", litellm_id="openai/gpt-4o"),
        ModelCapability(model_id="llama-3.3-70b", provider="GROQ", litellm_id="groq/llama-3.3-70b"),
        ModelCapability(model_id="qwen2.5-coder", provider="OLLAMA", litellm_id="ollama/qwen2.5-coder"),
    ]


@pytest.mark.asyncio
async def test_stream_completion_local_only_never_calls_cloud(monkeypatch):
    called_models = []

    async def _fake_acompletion(**kwargs):
        called_models.append(kwargs["model"])

        async def _gen():
            class _Delta:
                content = "local token"

            class _Choice:
                delta = _Delta()

            class _Chunk:
                choices = [_Choice()]

            yield _Chunk()

        return _gen()

    monkeypatch.setattr(router_mod.litellm, "acompletion", _fake_acompletion)
    router = ModelRouter()
    deltas = []

    async def _on_delta(d):
        deltas.append(d)

    res = await router.stream_completion(
        messages=[{"role": "user", "content": "hi"}],
        configured_keys={"OPENAI": ["sk-test-12345678901234567890"]},
        candidates=_cloud_and_local_candidates(),
        local_only=True,
        on_delta=_on_delta,
    )
    assert res["success"] is True
    assert res["provider"] == "OLLAMA"
    assert called_models == ["ollama/qwen2.5-coder"]
    assert deltas == ["local token"]


@pytest.mark.asyncio
async def test_allowed_providers_and_preferred_model_are_enforced(monkeypatch):
    called_models = []

    async def _fake_acompletion(**kwargs):
        called_models.append(kwargs["model"])
        raise RuntimeError("rate limit 429")

    monkeypatch.setattr(router_mod.litellm, "acompletion", _fake_acompletion)
    router = ModelRouter()

    res = await router.execute_completion(
        messages=[{"role": "user", "content": "hi"}],
        candidates=_cloud_and_local_candidates(),
        allowed_providers=["GROQ"],
        preferred_model="openai/gpt-4o",  # Not in allowed_providers -> must be stripped
    )
    assert res["success"] is False
    # Fallback MUST NOT escape allowed_providers=["GROQ"]
    assert called_models == ["groq/llama-3.3-70b"] * 3  # bounded transient retry; never escapes allowlist
    assert len(res["fallback_chain"]) == 1
    assert res["fallback_chain"][0]["provider"] == "GROQ"


@pytest.mark.asyncio
async def test_router_redacts_secrets_in_errors_and_fallback_history(monkeypatch):
    secret = "sk-SUPERSECRETKEY1234567890ABCDEF"

    async def _fake_acompletion(**kwargs):
        raise RuntimeError(f"401 Unauthorized for Bearer {secret} at https://api.test?key={secret}")

    monkeypatch.setattr(router_mod.litellm, "acompletion", _fake_acompletion)
    router = ModelRouter()

    res = await router.execute_completion(
        messages=[{"role": "user", "content": "hi"}],
        configured_keys={"OPENAI": [secret]},
        candidates=[ModelCapability(model_id="gpt-4o", provider="OPENAI", litellm_id="openai/gpt-4o")],
    )
    assert res["success"] is False
    assert secret not in res["error"]
    assert secret not in res["fallback_chain"][0]["error"]
    assert all(secret not in h["error"] for h in router.fallback_history)


def test_context_budget_preserves_system_and_latest_turns():
    msgs = [
        {"role": "system", "content": "SYS"},
        {"role": "user", "content": "A" * 500},
        {"role": "assistant", "content": "B" * 500},
        {"role": "user", "content": "RECENT_1"},
        {"role": "assistant", "content": "RECENT_2"},
    ]
    trimmed = router_mod._apply_context_budget(msgs, max_context_chars=50)
    assert trimmed[0]["role"] == "system" and trimmed[0]["content"] == "SYS"
    assert [m["content"] for m in trimmed[1:]] == ["RECENT_1", "RECENT_2"]
    assert sum(len(str(m.get("content") or "")) for m in trimmed) <= 50


def test_context_budget_rejects_system_messages_exceeding_budget():
    msgs = [
        {"role": "system", "content": "S" * 120},
        {"role": "user", "content": "hi"},
    ]
    with pytest.raises(router_mod.ContextBudgetError, match="system messages"):
        router_mod._apply_context_budget(msgs, max_context_chars=100)


def test_context_budget_rejects_newest_message_exceeding_remaining_budget():
    msgs = [
        {"role": "system", "content": "S" * 40},
        {"role": "user", "content": "old"},
        {"role": "user", "content": "U" * 70},
    ]
    with pytest.raises(router_mod.ContextBudgetError, match="newest message"):
        router_mod._apply_context_budget(msgs, max_context_chars=100)


@pytest.mark.asyncio
async def test_execute_and_stream_completion_do_not_call_provider_on_budget_error(monkeypatch):
    provider_calls = []

    async def _fail_if_called(**kwargs):
        provider_calls.append(kwargs)
        raise AssertionError("Provider must not be called when context budget is exceeded")

    monkeypatch.setattr(router_mod.litellm, "acompletion", _fail_if_called)
    router = ModelRouter()
    over_budget_msgs = [
        {"role": "system", "content": "S" * 30},
        {"role": "user", "content": "U" * 80},
    ]

    exec_res = await router.execute_completion(
        messages=over_budget_msgs,
        candidates=_cloud_and_local_candidates(),
        max_context_chars=100,
    )
    assert exec_res["success"] is False
    assert "context budget" in exec_res["error"].lower()
    assert exec_res["fallback_attempts"] == 0
    assert exec_res["fallback_chain"] == []

    stream_res = await router.stream_completion(
        messages=over_budget_msgs,
        candidates=_cloud_and_local_candidates(),
        max_context_chars=100,
    )
    assert stream_res["success"] is False
    assert "context budget" in stream_res["error"].lower()
    assert stream_res["fallback_attempts"] == 0
    assert stream_res["fallback_chain"] == []

    assert provider_calls == []


@pytest.mark.asyncio
async def test_local_only_does_not_fallback_to_stale_registry_models(monkeypatch):
    called_models = []

    async def _fake_acompletion(**kwargs):
        called_models.append(kwargs["model"])
        raise AssertionError("No stale model should be attempted")

    monkeypatch.setattr(router_mod.litellm, "acompletion", _fake_acompletion)
    router = ModelRouter()

    result = await router.execute_completion(
        messages=[{"role": "user", "content": "hello"}],
        candidates=[],
        local_only=True,
        preferred_model="qwen3:4b-instruct-2507-q4_K_M",
    )

    assert result["success"] is False
    assert "no installed Ollama model was discovered" in result["error"]
    assert called_models == []


@pytest.mark.asyncio
async def test_dahl_model_routes_through_openai_compatible_adapter_with_tools_and_streaming(monkeypatch):
    calls = []

    async def _fake_acompletion(**kwargs):
        calls.append(kwargs)

        async def _gen():
            class _Delta:
                content = "Dahl token"

            class _Choice:
                delta = _Delta()

            class _Chunk:
                choices = [_Choice()]

            yield _Chunk()

        return _gen()

    monkeypatch.setattr(router_mod.litellm, "acompletion", _fake_acompletion)
    router = ModelRouter()
    candidate = ModelCapability(
        model_id="MiniMaxAI/MiniMax-M2.7",
        provider="DAHL",
        litellm_id="openai/MiniMaxAI/MiniMax-M2.7",
        api_base="https://inference.dahl.global/v1",
        context_window=180000,
        supports_tools=True,
        supports_streaming=True,
        supports_vision=False,
    )
    deltas = []

    async def _on_delta(value):
        deltas.append(value)

    result = await router.stream_completion(
        messages=[{"role": "user", "content": "Inspect this repository"}],
        configured_keys={"DAHL": ["dahl-test-secret"]},
        candidates=[candidate],
        preferred_model="openai/MiniMaxAI/MiniMax-M2.7",
        on_delta=_on_delta,
    )

    assert result["success"] is True
    assert result["provider"] == "DAHL"
    assert deltas == ["Dahl token"]
    assert calls[0]["model"] == "openai/MiniMaxAI/MiniMax-M2.7"
    assert calls[0]["api_base"] == "https://inference.dahl.global/v1"
    assert calls[0]["api_key"] == "dahl-test-secret"
    assert calls[0]["stream"] is True


@pytest.mark.asyncio
async def test_dahl_model_forwards_openai_function_tools(monkeypatch):
    calls = []

    async def _fake_acompletion(**kwargs):
        calls.append(kwargs)
        return object()

    monkeypatch.setattr(router_mod.litellm, "acompletion", _fake_acompletion)
    router = ModelRouter()
    tools = [{
        "type": "function",
        "function": {
            "name": "inspect_workspace",
            "description": "Inspect the current workspace",
            "parameters": {"type": "object", "properties": {}},
        },
    }]
    candidate = ModelCapability(
        model_id="MiniMaxAI/MiniMax-M2.7",
        provider="DAHL",
        litellm_id="openai/MiniMaxAI/MiniMax-M2.7",
        api_base="https://inference.dahl.global/v1",
        supports_tools=True,
    )

    result = await router.execute_completion(
        messages=[{"role": "user", "content": "Inspect this workspace"}],
        tools=tools,
        configured_keys={"DAHL": ["dahl-test-secret"]},
        candidates=[candidate],
        preferred_model="openai/MiniMaxAI/MiniMax-M2.7",
    )

    assert result["success"] is True
    assert calls[0]["tools"] == tools
    assert calls[0]["tool_choice"] == "auto"
    assert calls[0]["api_base"] == "https://inference.dahl.global/v1"


@pytest.mark.asyncio
async def test_local_only_rejects_unmatched_preferred_model(monkeypatch):
    called_models = []

    async def _fake_acompletion(**kwargs):
        called_models.append(kwargs["model"])
        raise AssertionError("A different model must not replace the user's selection")

    monkeypatch.setattr(router_mod.litellm, "acompletion", _fake_acompletion)
    router = ModelRouter()

    result = await router.execute_completion(
        messages=[{"role": "user", "content": "hello"}],
        candidates=[
            ModelCapability(
                model_id="qwen2.5-coder:7b",
                provider="OLLAMA",
                litellm_id="ollama/qwen2.5-coder:7b",
            )
        ],
        local_only=True,
        preferred_model="qwen3:4b-instruct-2507-q4_K_M",
    )

    assert result["success"] is False
    assert "Selected local model" in result["error"]
    assert "qwen3:4b-instruct-2507-q4_K_M" in result["error"]
    assert called_models == []
