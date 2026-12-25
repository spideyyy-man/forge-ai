"""Record what each model call cost and tell the user when Forge switches models."""
import json
import logging
import sys
import uuid
from contextvars import ContextVar
from typing import Any, Optional

logger = logging.getLogger(__name__)

# A model passed over because its free requests are used up: worth telling the user, but no call was made.
SKIPPED = "daily_limit"

# Set once at the start of a run; asyncio tasks inherit it, so the router needs no extra arguments.
_context: ContextVar[Optional[tuple[str, str]]] = ContextVar("forge_usage_context", default=None)


def set_usage_context(user_id: str, conversation_id: str) -> None:
    _context.set((str(user_id), str(conversation_id)))


def _estimate(value: Any) -> int:
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return (len(text) + 3) // 4


def _tokens(result: dict, messages: list) -> tuple[int, int, bool]:
    response = result.get("response")
    usage = result.get("usage") or getattr(response, "usage", None)
    prompt = getattr(usage, "prompt_tokens", None)
    completion = getattr(usage, "completion_tokens", None)
    if isinstance(prompt, int) and isinstance(completion, int):
        return prompt, completion, False
    output = result.get("text")
    if output is None:
        try:
            message = response.choices[0].message
            calls = getattr(message, "tool_calls", None) or []
            output = (getattr(message, "content", None) or "") + "".join(
                str(getattr(c.function, "arguments", "")) for c in calls)
        except (AttributeError, IndexError, TypeError):
            output = ""
    return _estimate(messages), _estimate(output), True


def _cost(model: str, prompt: int, completion: int) -> Optional[float]:
    litellm = sys.modules.get("litellm")  # already loaded if a real call was made
    if litellm is None:
        return None
    try:
        return float(sum(litellm.cost_per_token(model=model, prompt_tokens=prompt, completion_tokens=completion)))
    except Exception:
        return None  # unknown price


async def announce_wait(seconds: int) -> None:
    """Tell the user a run is paused on a per-minute limit, not stuck."""
    context = _context.get()
    if context is None:
        return
    try:
        from app.websocket.manager import connection_manager
        await connection_manager.send_to_user(context[0], {
            "type": "agent_event", "event_type": "model_wait", "conversation_id": context[1], "seconds": seconds,
        })
    except Exception as exc:
        logger.warning("Could not announce a rate-limit wait: %s", type(exc).__name__)


async def record(result: dict, messages: list) -> None:
    """Store every attempt in a router result. Never breaks the completion it describes."""
    context = _context.get()
    if context is None:
        return
    try:
        from app.core.database import AsyncSessionLocal
        from app.models.usage import ModelUsage
        from app.websocket.manager import connection_manager

        user_id, conversation_id = context
        base = {"user_id": uuid.UUID(user_id), "conversation_id": uuid.UUID(conversation_id)}
        chain = result.get("fallback_chain") or []
        rows = [ModelUsage(**base, provider=a["provider"], model=a["model"], ok=False,
                           error_category=a.get("category") or "unknown") for a in chain]
        if result.get("success") and result.get("model_used"):
            prompt, completion, estimated = _tokens(result, messages)
            rows.append(ModelUsage(
                **base, provider=result["provider"], model=result["model_used"], ok=True,
                switched_from=chain[-1]["model"] if chain else None,
                prompt_tokens=prompt, completion_tokens=completion, estimated=estimated,
                latency_ms=result.get("latency_ms"), cost_usd=_cost(result["model_used"], prompt, completion),
            ))
        if not rows:
            return
        events = [{
            "type": "agent_event", "event_type": "model_call", "conversation_id": conversation_id,
            "provider": row.provider, "model": row.model, "ok": row.ok,
            "reason": row.error_category, "switched_from": row.switched_from,
        } for row in rows]
        async with AsyncSessionLocal() as db:
            db.add_all([row for row in rows if row.error_category != SKIPPED])
            await db.commit()
        for event in events:
            await connection_manager.send_to_user(user_id, event)
    except Exception as exc:
        logger.warning("Could not record model usage: %s", type(exc).__name__)
