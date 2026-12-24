"""Auto model selection: ranking, list trimming, cooldown, key handling, tool support."""
import pytest

import app.providers.router as router_mod
from app.providers.registry import ModelCapability
from app.providers.reliability import ProviderFailure, provider_health
from app.providers.router import ModelRouter, assemble_candidates, score_model


def _found(provider, model_id):
    return {"provider": provider, "model_id": model_id, "litellm_id": f"{provider.lower()}/{model_id}"}


def _cap(provider, model_id, **extra):
    return ModelCapability(**_found(provider, model_id), **extra)


def test_flagship_outranks_small_models_from_any_source():
    found = [_found("OPENAI", m) for m in ("babbage-002", "gpt-4o-mini", "gpt-5", "dall-e-3")]
    found.append(_found("GROQ", "llama-3.1-8b-instant"))
    ids = [c["model_id"] for c in assemble_candidates({"OPENAI", "GROQ"}, {}, set(), found)]
    assert ids[0] == "gpt-5"
    assert ids.index("gpt-4o-mini") < ids.index("llama-3.1-8b-instant")
    assert "babbage-002" not in ids and "dall-e-3" not in ids
    assert score_model("gemini-2.5-pro") == 188  # "mini" inside "gemini" is not a small model
    assert score_model("qwen3:free") > score_model("claude-opus")


def test_trim_keeps_preferred_model_and_every_provider():
    found = [_found("OPENAI", f"gpt-5-v{i}") for i in range(20)]
    found += [_found("OPENAI", "gpt-4o-mini"), _found("ACME", "weak-7b")]
    ids = [c["model_id"] for c in assemble_candidates(
        {"OPENAI", "ACME"}, {}, set(), found, limit=5, preferred="gpt-4o-mini")]
    assert len(ids) == 5 and "gpt-4o-mini" in ids and "weak-7b" in ids


def _fake(monkeypatch, errors):
    calls = []

    async def _acompletion(**kwargs):
        calls.append((kwargs["model"], kwargs.get("api_key")))
        error = errors.get(kwargs["model"]) or errors.get(kwargs.get("api_key"))
        if error:
            raise RuntimeError(error)
        return object()

    monkeypatch.setattr(router_mod.litellm, "acompletion", _acompletion)
    return calls


async def _run(candidates, keys=("k1",), **kwargs):
    return await ModelRouter().execute_completion(
        messages=[{"role": "user", "content": "hi"}], candidates=candidates,
        configured_keys={"A": list(keys), "B": ["kb"]}, **kwargs)


@pytest.mark.asyncio
async def test_cooling_model_goes_last_unless_pinned(monkeypatch):
    models = [_cap("A", "one"), _cap("B", "two")]
    provider_health.record_failure("A", "a/one", ProviderFailure("rate_limited", 429, True))
    calls = _fake(monkeypatch, {})
    await _run(models)
    await _run(models, preferred_model="a/one")
    assert [m for m, _ in calls] == ["b/two", "a/one"]


@pytest.mark.asyncio
async def test_rate_limited_key_rotates_without_retrying(monkeypatch):
    router_mod._key_cursor.pop("A", None)
    calls = _fake(monkeypatch, {"k1": "429 rate limit"})
    result = await _run([_cap("A", "one")], keys=("k1", "k2"))
    assert result["success"] and calls == [("a/one", "k1"), ("a/one", "k2")]


@pytest.mark.asyncio
async def test_rejected_key_is_not_reused_for_other_models(monkeypatch):
    calls = _fake(monkeypatch, {"k1": "401 unauthorized"})
    result = await _run([_cap("A", "one"), _cap("A", "two"), _cap("B", "three")])
    assert result["success"] and [m for m, _ in calls] == ["a/one", "b/three"]


@pytest.mark.asyncio
async def test_tool_tasks_skip_models_without_tools(monkeypatch):
    calls = _fake(monkeypatch, {})
    tools = [{"type": "function", "function": {"name": "x"}}]
    models = [_cap("A", "chat-only", supports_tools=False), _cap("B", "two")]
    assert (await _run(models, tools=tools))["model_used"] == "b/two"
    assert not (await _run(models[:1], tools=tools))["success"]
    assert [m for m, _ in calls] == ["b/two"]
