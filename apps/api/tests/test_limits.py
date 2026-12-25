"""Free requests left: read from the provider, respected by the router, never guessed."""
import time
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.providers.router as router_mod
from app.api.usage import get_limits
from app.core.security import encrypt_api_key
from app.models.base import Base
from app.models.provider import ProviderAccount, ProviderType
from app.models.registered_agent import RegisteredAgent  # noqa: F401  (registers tables)
from app.models.user import User
from app.providers import limits
from app.providers.registry import ModelCapability


@pytest.fixture(autouse=True)
def _no_readings(monkeypatch):
    monkeypatch.setattr(limits, "_seen", {})
    monkeypatch.setattr(limits, "_refreshed", {})


def _groq_response(remaining, reset="2m30s"):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="ok", tool_calls=None))],
        _hidden_params={"additional_headers": {
            "llm_provider-x-ratelimit-limit-requests": "100",
            "llm_provider-x-ratelimit-remaining-requests": str(remaining),
            "llm_provider-x-ratelimit-reset-requests": reset,
        }})


def _models(*names):
    return [ModelCapability(provider=n.split("/")[0].upper(), model_id=n.split("/", 1)[1], litellm_id=n) for n in names]


def test_groq_headers_are_read_and_expire():
    limits.note_headers("GROQ", "groq/m", "k", _groq_response(42, "1h2m3.5s"))
    [reading] = limits.readings("k")
    assert (reading["model"], reading["limit"], reading["remaining"]) == ("groq/m", 100, 42)
    assert limits.readings("someone-elses-key") == []
    assert limits.exhausted("GROQ", "groq/m", "k") is None
    limits.note_headers("GROQ", "groq/m", "k", _groq_response(0))
    assert limits.exhausted("GROQ", "groq/m", "k") > time.time()
    next(iter(limits._seen.values()))["resets_at"] = time.time() - 1
    assert limits.exhausted("GROQ", "groq/m", "k") is None and limits.readings("k") == []


def test_missing_or_odd_headers_claim_nothing():
    limits.note_headers("GROQ", "groq/m", "k", SimpleNamespace())
    limits.note_headers("GROQ", "groq/m", "k", _groq_response("soon"))
    limits.note_headers("GEMINI", "gemini/m", "k", _groq_response(5))
    assert limits.readings("k") == []


def _openrouter(monkeypatch, remaining):
    class Client:
        def __init__(self, **_): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *_): pass
        async def get(self, url, headers):
            assert url == limits.OPENROUTER_KEY_URL and headers["Authorization"] == "Bearer or-key"
            return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {
                "data": {"free_model_daily_requests": {"used": 50 - remaining, "limit": 50, "remaining": remaining}}})
    monkeypatch.setattr(limits.httpx, "AsyncClient", Client)


@pytest.mark.asyncio
async def test_openrouter_count_covers_every_free_model_but_not_paid_ones(monkeypatch):
    _openrouter(monkeypatch, 1)
    await limits.refresh_openrouter("or-key")
    limits.spend("OPENROUTER", "openrouter/a/b:free", "or-key")
    assert limits.exhausted("OPENROUTER", "openrouter/c/d:free", "or-key")
    assert limits.exhausted("OPENROUTER", "openrouter/c/d", "or-key") is None


@pytest.mark.asyncio
async def test_router_passes_over_a_model_with_no_requests_left(monkeypatch):
    limits.note_headers("GROQ", "groq/m", "k", _groq_response(0))
    called = []

    async def fake(**kwargs):
        called.append(kwargs["model"])
        return _groq_response(9)

    monkeypatch.setattr(router_mod.litellm, "acompletion", fake)
    result = await router_mod.ModelRouter().execute_completion(
        messages=[{"role": "user", "content": "hi"}], candidates=_models("groq/m", "b/two"),
        configured_keys={"GROQ": ["k"], "B": ["k"]}, preferred_model="groq/m")
    assert called == ["b/two"] and result["model_used"] == "b/two"
    assert result["fallback_chain"][0]["category"] == "daily_limit"  # the user hears why their pick was not used

    alone = await router_mod.ModelRouter().stream_completion(
        messages=[{"role": "user", "content": "hi"}], candidates=_models("groq/m"), configured_keys={"GROQ": ["k"]})
    assert not alone["success"] and "free requests are used up" in alone["error"] and called == ["b/two"]


class _TooMany(Exception):
    status_code = 429

    def __init__(self, seconds):
        super().__init__("rate limit")
        self.response = SimpleNamespace(status_code=429, headers={"retry-after": str(seconds)})


@pytest.mark.asyncio
@pytest.mark.parametrize("seconds, calls, ok", [(20, 2, True), (3600, 1, False)])
async def test_short_limits_are_waited_out_and_long_ones_reported(monkeypatch, seconds, calls, ok):
    seen, slept = [], []

    async def fake(**kwargs):
        seen.append(1)
        if len(seen) == 1:
            raise _TooMany(seconds)
        return _groq_response(9)

    async def sleep(delay):
        slept.append(delay)

    monkeypatch.setattr(router_mod.litellm, "acompletion", fake)
    monkeypatch.setattr(router_mod.asyncio, "sleep", sleep)
    result = await router_mod.ModelRouter().execute_completion(
        messages=[{"role": "user", "content": "hi"}], candidates=_models("groq/m"), configured_keys={"GROQ": ["k"]})
    assert (len(seen), result["success"]) == (calls, ok)
    assert slept == ([21.0] if ok else [])


@pytest.mark.asyncio
async def test_limits_endpoint_shows_only_the_owners_keys(monkeypatch, tmp_path):
    _openrouter(monkeypatch, 38)
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'l.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    user_id = uuid.uuid4()
    async with async_sessionmaker(engine, expire_on_commit=False)() as db:
        db.add(User(id=user_id, email="a@example.com", username="aaa", hashed_password="x"))
        await db.flush()
        for kind, key in ((ProviderType.OPENROUTER, "or-key"), (ProviderType.GOOGLE, "g-key")):
            db.add(ProviderAccount(user_id=user_id, provider_type=kind, display_name=kind.value,
                                   encrypted_api_key=encrypt_api_key(key), is_enabled=True))
        await db.commit()
        mine = await get_limits(current_user=SimpleNamespace(id=user_id), db=db)
        other = await get_limits(current_user=SimpleNamespace(id=uuid.uuid4()), db=db)
    await engine.dispose()
    rows = {p["provider"]: p["free_requests"] for p in mine["providers"]}
    assert rows["OPENROUTER"][0]["remaining"] == 38 and rows["OPENROUTER"][0]["limit"] == 50
    assert rows["GOOGLE"] == []
    assert mine["requests_per_task"] is None and other["providers"] == []
    assert "or-key" not in str(mine)
