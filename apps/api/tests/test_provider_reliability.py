"""Provider reliability and strict-routing regression tests."""
import asyncio
from types import SimpleNamespace

import pytest

from app.providers.reliability import classify_provider_error, retry_delay, ProviderHealthRegistry, ProviderFailure
import app.providers.router as router_mod
from app.providers.registry import ModelCapability
from app.providers.router import ModelRouter


class HTTPFailure(Exception):
    def __init__(self, status_code, headers=None):
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code
        self.response = SimpleNamespace(status_code=status_code, headers=headers or {})


@pytest.mark.parametrize("status,category,retryable", [
    (400, "invalid_request", False),
    (401, "authentication", False),
    (402, "insufficient_credits", False),
    (429, "rate_limited", True),
    (502, "upstream_unavailable", True),
    (503, "upstream_unavailable", True),
    (504, "upstream_unavailable", True),
])
def test_provider_error_classification(status, category, retryable):
    failure = classify_provider_error(HTTPFailure(status))
    assert failure.category == category
    assert failure.retryable is retryable


def test_retry_after_and_backoff_are_bounded():
    failure = classify_provider_error(HTTPFailure(429, {"Retry-After": "3"}))
    assert retry_delay(failure, 1) == 3
    assert retry_delay(ProviderFailure("timeout", None, True), 10, cap=4, jitter=1) == 4


def test_provider_health_registry_tracks_success_and_failure():
    health = ProviderHealthRegistry()
    health.record_success("DAHL", "model-a", 123.0)
    assert health.snapshot()[0]["healthy"] is True
    health.record_failure("DAHL", "model-a", ProviderFailure("rate_limited", 429, True))
    item = health.snapshot()[0]
    assert item["healthy"] is False
    assert item["last_error_category"] == "rate_limited"
    assert item["last_success_at"] is not None


@pytest.mark.asyncio
async def test_router_retries_transient_provider_errors_with_bounded_attempts(monkeypatch):
    calls = []
    sleeps = []

    async def fake_sleep(delay):
        sleeps.append(delay)

    async def fake_completion(**kwargs):
        calls.append(kwargs)
        if len(calls) < 3:
            raise HTTPFailure(503)
        return SimpleNamespace(choices=[])

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(router_mod.litellm, "acompletion", fake_completion)
    router = ModelRouter()
    model = ModelCapability(model_id="gpt-4o", provider="OPENAI", litellm_id="openai/gpt-4o")
    result = await router.execute_completion(
        messages=[{"role": "user", "content": "hello"}],
        configured_keys={"OPENAI": ["test-key"]},
        candidates=[model],
        strict_model=True,
        preferred_model="openai/gpt-4o",
    )
    assert result["success"] is True
    assert len(calls) == 3
    assert len(sleeps) == 2


@pytest.mark.asyncio
async def test_strict_model_pin_never_silently_switches_after_failure(monkeypatch):
    calls = []

    async def fake_completion(**kwargs):
        calls.append(kwargs["model"])
        raise HTTPFailure(400)

    monkeypatch.setattr(router_mod.litellm, "acompletion", fake_completion)
    router = ModelRouter()
    models = [
        ModelCapability(model_id="gpt-4o", provider="OPENAI", litellm_id="openai/gpt-4o"),
        ModelCapability(model_id="claude-sonnet", provider="ANTHROPIC", litellm_id="anthropic/claude-sonnet"),
    ]
    result = await router.execute_completion(
        messages=[{"role": "user", "content": "hello"}],
        configured_keys={"OPENAI": ["key-a"], "ANTHROPIC": ["key-b"]},
        candidates=models,
        preferred_model="openai/gpt-4o",
        strict_model=True,
    )
    assert result["success"] is False
    assert calls == ["openai/gpt-4o"]


@pytest.mark.asyncio
async def test_strict_model_pin_rejects_unresolved_model_without_provider_call(monkeypatch):
    calls = []

    async def fake_completion(**kwargs):
        calls.append(kwargs)

    monkeypatch.setattr(router_mod.litellm, "acompletion", fake_completion)
    result = await ModelRouter().execute_completion(
        messages=[{"role": "user", "content": "hello"}],
        candidates=[ModelCapability(model_id="gpt-4o", provider="OPENAI", litellm_id="openai/gpt-4o")],
        preferred_model="not-installed",
        strict_model=True,
    )
    assert result["success"] is False
    assert "Strict model pin could not resolve" in result["error"]
    assert calls == []


def test_litellm_facade_loads_module_on_demand_and_suppresses_debug(monkeypatch):
    fake_module = SimpleNamespace(suppress_debug_info=False)
    imported = []

    def fake_import(name):
        imported.append(name)
        return fake_module

    monkeypatch.setattr(router_mod.importlib, "import_module", fake_import)
    loaded = router_mod.litellm.load()

    assert loaded is fake_module
    assert imported == ["litellm"]
    assert fake_module.suppress_debug_info is True


@pytest.mark.asyncio
async def test_non_retryable_authentication_failure_is_not_retried(monkeypatch):
    calls = []

    async def fake_completion(**kwargs):
        calls.append(kwargs)
        raise HTTPFailure(401)

    monkeypatch.setattr(router_mod.litellm, "acompletion", fake_completion)
    model = ModelCapability(model_id="gpt-4o", provider="OPENAI", litellm_id="openai/gpt-4o")
    result = await ModelRouter().execute_completion(
        messages=[{"role": "user", "content": "hello"}],
        configured_keys={"OPENAI": ["test-key"]},
        candidates=[model],
    )

    assert result["success"] is False
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_provider_request_retry_does_not_swallow_cancellation(monkeypatch):
    async def cancel_request(**kwargs):
        raise asyncio.CancelledError()

    monkeypatch.setattr(router_mod.litellm, "acompletion", cancel_request)
    with pytest.raises(asyncio.CancelledError):
        await router_mod._provider_request_with_retry(
            {"model": "openai/gpt-4o", "messages": []},
            provider="OPENAI",
            model="openai/gpt-4o",
            api_key=None,
        )


@pytest.mark.asyncio
async def test_execute_completion_never_replays_after_stream_output_begins(monkeypatch):
    calls = []
    deltas = []

    async def broken_stream():
        yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="partial"))])
        raise HTTPFailure(503)

    async def fake_completion(**kwargs):
        calls.append(kwargs)
        return broken_stream()

    async def on_delta(value):
        deltas.append(value)

    monkeypatch.setattr(router_mod.litellm, "acompletion", fake_completion)
    models = [
        ModelCapability(model_id="gpt-4o", provider="OPENAI", litellm_id="openai/gpt-4o"),
        ModelCapability(model_id="claude-sonnet", provider="ANTHROPIC", litellm_id="anthropic/claude-sonnet"),
    ]
    tools = [{"type": "function", "function": {"name": "inspect", "parameters": {"type": "object"}}}]
    result = await ModelRouter().execute_completion(
        messages=[{"role": "user", "content": "inspect"}],
        tools=tools,
        configured_keys={"OPENAI": ["key-a"], "ANTHROPIC": ["key-b"]},
        candidates=models,
        stream=True,
        on_delta=on_delta,
    )

    assert result["success"] is False
    assert "fallback was stopped" in result["error"]
    assert len(calls) == 1
    assert calls[0]["model"] == "openai/gpt-4o"
    assert calls[0]["stream"] is True
    assert deltas == ["partial"]


@pytest.mark.asyncio
async def test_stream_completion_never_switches_models_after_partial_output(monkeypatch):
    calls = []
    deltas = []

    async def broken_stream():
        yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="partial"))])
        raise HTTPFailure(503)

    async def fake_completion(**kwargs):
        calls.append(kwargs)
        return broken_stream()

    async def on_delta(value):
        deltas.append(value)

    monkeypatch.setattr(router_mod.litellm, "acompletion", fake_completion)
    models = [
        ModelCapability(model_id="gpt-4o", provider="OPENAI", litellm_id="openai/gpt-4o"),
        ModelCapability(model_id="claude-sonnet", provider="ANTHROPIC", litellm_id="anthropic/claude-sonnet"),
    ]
    result = await ModelRouter().stream_completion(
        messages=[{"role": "user", "content": "hello"}],
        configured_keys={"OPENAI": ["key-a"], "ANTHROPIC": ["key-b"]},
        candidates=models,
        on_delta=on_delta,
    )

    assert result["success"] is False
    assert "fallback was stopped" in result["error"]
    assert len(calls) == 1
    assert calls[0]["model"] == "openai/gpt-4o"
    assert deltas == ["partial"]
