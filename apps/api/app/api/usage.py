"""Usage totals, provider status and switch history for the signed-in user."""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.conversation import Conversation
from app.models.usage import ModelUsage
from app.models.user import User

router = APIRouter()


def _empty() -> dict:
    return {"calls": 0, "failures": 0, "prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0,
            "unpriced_calls": 0, "estimated_calls": 0}


def _add(total: dict, row: ModelUsage) -> None:
    total["calls"] += 1
    if not row.ok:
        total["failures"] += 1
        return
    total["prompt_tokens"] += row.prompt_tokens
    total["completion_tokens"] += row.completion_tokens
    total["estimated_calls"] += int(row.estimated)
    if row.cost_usd is None:
        total["unpriced_calls"] += 1
    else:
        total["cost_usd"] += row.cost_usd


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)  # SQLite drops the zone


def _status(last: ModelUsage, now: datetime) -> str:
    """What the most recent call says about a provider; not a live probe or a quota reading."""
    age = (now - _utc(last.created_at)).total_seconds()
    if last.ok:
        return "ready"
    if last.error_category == "authentication":
        return "key_rejected"
    if last.error_category == "insufficient_credits":
        return "out_of_credits"
    if last.error_category == "rate_limited" and age < 60:
        return "cooling"
    return "failing" if age < 600 else "ready"


@router.get("")
async def get_usage(
    days: int = Query(default=30, ge=1, le=365),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    # shortcut: aggregates in Python; move to SQL GROUP BY if a user passes ~100k calls.
    rows = (await db.execute(
        select(ModelUsage)
        .where(ModelUsage.user_id == current_user.id, ModelUsage.created_at >= now - timedelta(days=days))
        .order_by(ModelUsage.created_at)
    )).scalars().all()

    total = _empty()
    providers: dict[str, dict] = {}
    daily: dict[str, dict] = {}
    tasks: dict = {}
    last: dict[str, ModelUsage] = {}
    for row in rows:
        _add(total, row)
        _add(providers.setdefault(row.provider, _empty()), row)
        _add(daily.setdefault(_utc(row.created_at).date().isoformat(), _empty()), row)
        if row.conversation_id:
            _add(tasks.setdefault(row.conversation_id, _empty()), row)
        last[row.provider] = row

    recent = list(tasks)[-10:][::-1]
    titles = dict((await db.execute(
        select(Conversation.id, Conversation.title)
        .where(Conversation.id.in_(recent), Conversation.user_id == current_user.id)
    )).all()) if recent else {}

    return {
        "days": days,
        "total": total,
        "providers": [{"provider": name, "status": _status(last[name], now), **data}
                      for name, data in sorted(providers.items())],
        "daily": [{"date": date, **data} for date, data in daily.items()],
        "tasks": [{"conversation_id": str(cid), "title": titles.get(cid) or "Deleted conversation", **tasks[cid]}
                  for cid in recent],
        "switches": [{"at": _utc(r.created_at).isoformat(), "provider": r.provider, "model": r.model,
                      "reason": r.error_category}
                     for r in rows if not r.ok][-20:][::-1],
    }
