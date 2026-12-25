"""Provider failure classification, bounded retry policy, and lightweight health tracking."""
from __future__ import annotations

import random
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Optional


@dataclass(frozen=True)
class ProviderFailure:
    category: str
    status_code: Optional[int]
    retryable: bool
    retry_after_seconds: Optional[float] = None


def _status_code(exc: Exception) -> Optional[int]:
    for obj in (exc, getattr(exc, "response", None), getattr(exc, "last_response", None)):
        if obj is None:
            continue
        for attr in ("status_code", "status", "http_status"):
            value = getattr(obj, attr, None)
            try:
                if value is not None:
                    return int(value)
            except (TypeError, ValueError):
                pass
    return None


def _retry_after(exc: Exception) -> Optional[float]:
    response = getattr(exc, "response", None) or getattr(exc, "last_response", None)
    headers = (getattr(response, "headers", None) or getattr(exc, "headers", None)
               or getattr(exc, "litellm_response_headers", None) or {})
    value = headers.get("Retry-After") or headers.get("retry-after")
    if value is None:
        return None
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        try:
            dt = parsedate_to_datetime(str(value))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return max(0.0, (dt - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None


def classify_provider_error(exc: Exception) -> ProviderFailure:
    """Classify provider failures without relying only on vendor-specific exception classes."""
    if isinstance(exc, (TimeoutError,)) or "timeout" in exc.__class__.__name__.lower() or "timed out" in str(exc).lower():
        return ProviderFailure("timeout", _status_code(exc), True, _retry_after(exc))
    status = _status_code(exc)
    message = str(exc).lower()
    if status is None:
        for code in (400, 401, 402, 403, 404, 408, 409, 429, 500, 502, 503, 504):
            if str(code) in message:
                status = code
                break
    if status == 429 or any(term in message for term in ("rate limit", "ratelimit", "too many requests", "resource_exhausted")):
        return ProviderFailure("rate_limited", status or 429, True, _retry_after(exc))
    if status in (401, 403):
        return ProviderFailure("authentication", status, False)
    if status == 402 or "insufficient" in message and "token" in message:
        return ProviderFailure("insufficient_credits", status or 402, False)
    if status == 400:
        return ProviderFailure("invalid_request", status, False)
    if status == 404:
        return ProviderFailure("model_or_endpoint_not_found", status, False)
    if status in (408, 500, 502, 503, 504):
        return ProviderFailure("upstream_unavailable", status, True, _retry_after(exc))
    if status is not None and status >= 500:
        return ProviderFailure("upstream_unavailable", status, True, _retry_after(exc))
    if status is not None and status >= 400:
        return ProviderFailure("request_rejected", status, False)
    if any(term in message for term in ("connection reset", "connection refused", "temporarily unavailable", "service unavailable")):
        return ProviderFailure("transport_unavailable", status, True, _retry_after(exc))
    return ProviderFailure("unknown", status, False)


MAX_RETRY_DELAY = 8.0


def retry_delay(failure: ProviderFailure, attempt: int, *, base: float = 0.5, cap: float = MAX_RETRY_DELAY, jitter=None) -> float:
    """Bounded exponential backoff; Retry-After is respected but capped."""
    if failure.retry_after_seconds is not None:
        return min(cap, max(0.0, failure.retry_after_seconds))
    rand = jitter if jitter is not None else random.uniform(0.0, 1.0)
    return min(cap, base * (2 ** max(0, attempt - 1)) * (0.5 + rand))


_COOLDOWN_SECONDS = {
    "rate_limited": 60, "timeout": 30, "upstream_unavailable": 30, "transport_unavailable": 30,
    "insufficient_credits": 600, "model_or_endpoint_not_found": 600, "request_rejected": 600,
}


class ProviderHealthRegistry:
    """Process-local health observations; never treated as proof that a provider is permanently down."""
    def __init__(self):
        self._items: dict[str, dict[str, Any]] = {}

    def record_success(self, provider: str, model: str, latency_ms: Optional[float] = None) -> None:
        self._items[f"{provider}:{model}"] = {
            "provider": provider, "model": model, "healthy": True,
            "last_success_at": time.time(), "last_failure_at": None,
            "last_error_category": None, "last_latency_ms": latency_ms,
        }

    def record_failure(self, provider: str, model: str, failure: ProviderFailure) -> None:
        key = f"{provider}:{model}"
        item = self._items.setdefault(key, {"provider": provider, "model": model, "last_success_at": None, "last_latency_ms": None})
        item.update({"healthy": False, "last_failure_at": time.time(), "last_error_category": failure.category})
        seconds = _COOLDOWN_SECONDS.get(failure.category, 0)
        if failure.retry_after_seconds is not None:
            seconds = min(failure.retry_after_seconds, 600)
        item["retry_at"] = time.time() + seconds

    def cooling_down(self, provider: str, model: str) -> bool:
        """True shortly after a failure that is likely to repeat."""
        item = self._items.get(f"{provider}:{model}")
        if not item or item["healthy"]:
            return False
        return time.time() < item.get("retry_at", 0)

    def snapshot(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self._items.values()]


provider_health = ProviderHealthRegistry()
