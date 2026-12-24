"""Usage recording and the /api/usage summary."""
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.core.database as database
import app.providers.router as router_mod
from app.api.usage import get_usage
from app.models.base import Base
from app.models.registered_agent import RegisteredAgent  # noqa: F401  (registers tables)
from app.models.usage import ModelUsage
from app.providers.registry import ModelCapability
from app.providers.usage import set_usage_context


@pytest.mark.asyncio
async def test_calls_and_switches_are_recorded_without_content(monkeypatch, tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'u.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(database, "AsyncSessionLocal", sessions)

    async def fake(**kwargs):
        if kwargs["model"] == "a/one":
            raise RuntimeError("429 rate limit")
        message = SimpleNamespace(content="SECRET ANSWER", tool_calls=None)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)],
                               usage=SimpleNamespace(prompt_tokens=11, completion_tokens=7))

    monkeypatch.setattr(router_mod.litellm, "acompletion", fake)
    user_id = uuid.uuid4()
    set_usage_context(user_id, uuid.uuid4())
    models = [ModelCapability(provider=p, model_id=m, litellm_id=f"{p.lower()}/{m}")
              for p, m in (("A", "one"), ("B", "two"))]
    result = await router_mod.ModelRouter().execute_completion(
        messages=[{"role": "user", "content": "SECRET PROMPT"}], candidates=models,
        configured_keys={"A": ["k"], "B": ["k"]})
    assert result["success"]

    async with sessions() as db:
        rows = (await db.execute(select(ModelUsage))).scalars().all()
        summary = await get_usage(days=1, current_user=SimpleNamespace(id=user_id), db=db)
        other = await get_usage(days=1, current_user=SimpleNamespace(id=uuid.uuid4()), db=db)
    await engine.dispose()

    assert "SECRET" not in str([vars(row) for row in rows])
    assert summary["total"]["calls"] == 2 and summary["total"]["failures"] == 1
    assert summary["total"]["prompt_tokens"] == 11 and summary["total"]["estimated_calls"] == 0
    assert {p["provider"]: p["status"] for p in summary["providers"]} == {"A": "cooling", "B": "ready"}
    assert summary["switches"][0]["reason"] == "rate_limited"
    assert other["total"]["calls"] == 0
