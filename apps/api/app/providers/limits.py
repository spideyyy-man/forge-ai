"""Free requests left today, as reported by the provider. Nothing here is guessed.

OpenRouter reports an exact daily count for a key; Groq sends one per model with every response.
Other providers publish no machine-readable daily count, so they are left out.
"""
import hashlib
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Optional

import httpx

logger = logging.getLogger(__name__)

OPENROUTER_KEY_URL = "https://openrouter.ai/api/v1/key"
_REFRESH_SECONDS = 60
_ALL_FREE = "*"  # OpenRouter counts every free model against one daily total

# (hashed key, model) -> {"limit", "remaining", "resets_at", "seen_at"}
# shortcut: per process and lost on restart; store it if the API ever runs several workers.
_seen: dict[tuple[str, str], dict[str, float]] = {}
_refreshed: dict[str, float] = {}


def _key_id(api_key: str) -> str:
    return hashlib.sha256(api_key.encode()).hexdigest()[:24]


def _is_free_openrouter(provider: str, model: str) -> bool:
    return provider.upper() == "OPENROUTER" and (model.endswith(":free") or model.endswith("openrouter/free"))


def _slot(provider: str, model: str, api_key: Optional[str]) -> Optional[tuple[str, str]]:
    if not api_key:
        return None
    if _is_free_openrouter(provider, model):
        return _key_id(api_key), _ALL_FREE
    return (_key_id(api_key), model) if provider.upper() == "GROQ" else None


def _seconds(value: str) -> Optional[float]:
    """Groq durations look like "2m59.56s", "7.66s" or "120ms"."""
    parts = re.findall(r"([\d.]+)(ms|h|m|s)", value or "")
    units = {"h": 3600, "m": 60, "s": 1, "ms": 0.001}
    try:
        return sum(float(n) * units[u] for n, u in parts) if parts else None
    except ValueError:
        return None


def note_headers(provider: str, model: str, api_key: Optional[str], source: Any) -> None:
    """Read Groq's daily request headers from a LiteLLM response or error."""
    if provider.upper() != "GROQ" or not api_key:
        return
    hidden = getattr(source, "_hidden_params", None)
    headers: Any = (hidden.get("additional_headers") if isinstance(hidden, Mapping) else None) or getattr(
        getattr(source, "response", None), "headers", None) or {}
    read = lambda name: headers.get(f"llm_provider-{name}") or headers.get(name)  # noqa: E731
    try:
        limit = int(read("x-ratelimit-limit-requests"))
        remaining = int(read("x-ratelimit-remaining-requests"))
    except (TypeError, ValueError):
        return
    reset = _seconds(str(read("x-ratelimit-reset-requests") or ""))
    now = time.time()
    _seen[(_key_id(api_key), model)] = {
        "limit": limit, "remaining": max(0, remaining), "seen_at": now,
        "resets_at": now + (reset if reset is not None else 60),
    }


def spend(provider: str, model: str, api_key: Optional[str]) -> None:
    """Count a call to a free OpenRouter model between two readings of the key."""
    item = _seen.get(_slot(provider, model, api_key) or ("", ""))
    if item and _is_free_openrouter(provider, model):
        item["remaining"] = max(0, item["remaining"] - 1)


def exhausted(provider: str, model: str, api_key: Optional[str]) -> Optional[float]:
    """When the free requests come back, if the provider said none are left; otherwise None."""
    item = _seen.get(_slot(provider, model, api_key) or ("", ""))
    if not item or item["remaining"] > 0 or time.time() >= item["resets_at"]:
        return None
    return item["resets_at"]


async def refresh_openrouter(api_key: str, *, force: bool = False) -> None:
    """Ask OpenRouter how many free requests this key has left today. Failure leaves the last reading."""
    key_id = _key_id(api_key)
    now = time.time()
    if not force and now - _refreshed.get(key_id, 0) < _REFRESH_SECONDS:
        return
    _refreshed[key_id] = now
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            response = await client.get(OPENROUTER_KEY_URL, headers={"Authorization": f"Bearer {api_key}"})
            response.raise_for_status()
        daily = response.json()["data"]["free_model_daily_requests"]
        limit, remaining = int(daily["limit"]), int(daily["remaining"])
    except Exception as exc:
        logger.info("Could not read OpenRouter's daily limit: %s", type(exc).__name__)
        return
    tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    _seen[(key_id, _ALL_FREE)] = {
        "limit": limit, "remaining": max(0, remaining), "seen_at": now, "resets_at": tomorrow.timestamp(),
    }


def readings(api_key: str) -> list[dict]:
    """Current counts for one key. A reading older than its own reset says nothing, so it is dropped."""
    key_id, now = _key_id(api_key), time.time()
    return [
        {"model": None if model == _ALL_FREE else model, "limit": int(item["limit"]),
         "remaining": int(item["remaining"]),
         "resets_at": datetime.fromtimestamp(item["resets_at"], timezone.utc).isoformat()}
        for (owner, model), item in sorted(_seen.items())
        if owner == key_id and now < item["resets_at"]
    ]
