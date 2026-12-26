"""Multi-provider router with fallback and load/rate-limit recovery using LiteLLM."""
import asyncio
import logging
import re
from contextvars import ContextVar
from typing import List, Dict, Any, Optional, AsyncGenerator
import time
import importlib
from app.providers.registry import MODEL_REGISTRY, ModelCapability
from app.privacy.engine import PrivacyEngine
from app.providers import limits, usage
from app.providers.reliability import MAX_RETRY_DELAY, classify_provider_error, provider_health, retry_delay

logger = logging.getLogger(__name__)


class _LiteLLMFacade:
    """Load LiteLLM on demand without blocking the API event loop."""

    def load(self):
        module = importlib.import_module("litellm")
        module.suppress_debug_info = True
        return module

    async def acompletion(self, **kwargs):
        module = await asyncio.to_thread(self.load)
        if kwargs["model"].startswith("ollama/"):
            # LiteLLM's "ollama/" route has no real tool calls, and Ollama's own default context
            # silently drops the start of an agent's conversation. It also stays silent while it writes a
            # whole file, which takes a PC without a graphics card longer than LiteLLM's 10 minutes, and has
            # no length limit of its own: a small model that starts repeating itself would never end.
            kwargs = {"num_ctx": 16_384, "max_tokens": 8192, "timeout": 1800, **kwargs, "model": kwargs["model"].replace("ollama/", "ollama_chat/", 1)}
        return await module.acompletion(**kwargs)


# Keeping this facade patchable preserves isolated router tests without importing
# LiteLLM's large model metadata catalog during test collection or app startup.
litellm = _LiteLLMFacade()

_KEY_QUERY_RE = re.compile(r"([?&](?:key|api_key|token)=)[^&\s'\"]+", re.IGNORECASE)
_BEARER_RE = re.compile(r"(Bearer\s+)[^\s'\"]+", re.IGNORECASE)


def _redact_router_error(exc: Exception, api_key: Optional[str] = None) -> str:
    """Sanitize upstream provider exceptions so API keys never leak into logs or responses."""
    msg = str(exc) or exc.__class__.__name__
    if api_key and len(api_key) >= 4:
        msg = msg.replace(api_key, "[REDACTED]")
    msg = _KEY_QUERY_RE.sub(r"\1[REDACTED]", msg)
    msg = _BEARER_RE.sub(r"\1[REDACTED]", msg)
    msg = PrivacyEngine.redact_secrets(msg)
    return msg


class ContextBudgetError(ValueError):
    """Raised when required system or newest messages cannot fit within max_context_chars."""


def _apply_context_budget(
    messages: List[Dict[str, Any]],
    max_context_chars: Optional[int],
) -> List[Dict[str, Any]]:
    """Strictly bound total message character size while preserving system messages and newest turns.

    Raises ContextBudgetError if system messages alone exceed ``max_context_chars``,
    or if the newest non-system message cannot fit within the remaining budget.
    """
    if max_context_chars is None or not messages:
        return messages
    if max_context_chars <= 0:
        raise ContextBudgetError(
            f"Context budget exceeded: max_context_chars must be positive (got {max_context_chars})."
        )

    system_msgs = [m for m in messages if m.get("role") == "system"]
    other_msgs = [m for m in messages if m.get("role") != "system"]

    system_chars = sum(len(str(m.get("content") or "")) for m in system_msgs)
    if system_chars > max_context_chars:
        raise ContextBudgetError(
            f"Context budget exceeded: system messages require {system_chars} chars, "
            f"exceeding max_context_chars={max_context_chars}."
        )

    remaining = max_context_chars - system_chars
    kept: List[Dict[str, Any]] = []
    for m in reversed(other_msgs):
        cost = len(str(m.get("content") or ""))
        if cost > remaining:
            if not kept:
                raise ContextBudgetError(
                    f"Context budget exceeded: newest message requires {cost} chars, "
                    f"exceeding remaining budget of {remaining} chars "
                    f"(max_context_chars={max_context_chars})."
                )
            break
        kept.append(m)
        remaining -= cost

    kept.reverse()
    return system_msgs + kept


# Set per run: the user asked never to be billed through OpenRouter, where one key reaches both
# free and paid models. Tasks inherit it, so every model call in the run is covered.
_free_only: ContextVar[bool] = ContextVar("forge_openrouter_free_only", default=False)


def set_free_only(accounts) -> None:
    """Read the choice from the user's enabled provider accounts; one key asking for it is enough."""
    _free_only.set(any(
        str(getattr(a.provider_type, "value", a.provider_type)).upper() == "OPENROUTER"
        and bool((a.settings or {}).get("free_only"))
        for a in accounts
    ))


def _billing_allowed(provider: Any, model_id: Any) -> bool:
    if not _free_only.get() or str(provider).upper() != "OPENROUTER":
        return True
    return str(model_id).endswith(":free") or str(model_id) == "openrouter/free"


# Non-chat models that showing up in a provider's model list but must not be tried as a chat completion.
_NON_CHAT = ("dall-e", "sora", "babbage", "davinci", "realtime", "transcribe", "-search", "ocr", "tts", "embedding", "embed", "image", "imagen", "whisper", "audio", "live", "aqa", "veo", "vision-only", "rerank", "moderation", "guard")


# Strength guess for models the registry doesn't list, on the registry's coding+reasoning
# scale. First match wins.
# shortcut: name patterns go stale; replace with provider metadata or measured results.
_FAMILIES = tuple((re.compile(pattern), score) for pattern, score in (
    (r"fable", 197), (r"opus", 196), (r"sonnet", 194), (r"gpt-5|(^|/)o[34]($|-)", 192),
    (r"gemini.*pro", 188), (r"deepseek.*(r1|v[34]|reasoner)", 188), (r"qwen.*coder|qwen-?3", 182),
    (r"glm|kimi|minimax|gpt-4|gpt-oss-120b", 180), (r"codestral|devstral|mistral-large", 178),
    (r"gemini.*flash|deepseek", 178), (r"haiku", 176), (r"llama-?(3\.3|4)", 170), (r"llama", 150),
    (r"gemma", 140), (r"gpt-3", 110),
))
_SMALL_MODEL_RE = re.compile(r"(^|[-_/:.])(mini|nano|lite|haiku|instant|small|tiny|([1-9]|1[0-4])b)($|[-_:.])")


def score_model(model_id: str) -> int:
    mid = model_id.lower()
    score = next((value for pattern, value in _FAMILIES if pattern.search(mid)), 150)
    if _SMALL_MODEL_RE.search(mid):
        score -= 20
    if mid.endswith(":free"):  # free-first: aggregator free tiers go before their paid models
        score += 30
    return score


def assemble_candidates(configured_providers, avail, discovered_ok, all_discovered, limit: int = 12,
                        preferred: Optional[str] = None):
    """Merge the curated registry with live-discovered models into a ranked candidate list.

    - Keep registry models for configured providers, but DROP any the provider's live
      list says it doesn't have (kills stale/blocked IDs automatically).
    - Add discovered models the registry doesn't know about, ranked on the same scale.
    - The cut to `limit` keeps each provider's best model and the `preferred` one.
    Returns a list of {litellm_id, provider, model_id} dicts, best first.
    """
    known = []
    base_urls = {d["litellm_id"]: d.get("api_base") for d in all_discovered}
    for cap in MODEL_REGISTRY.values():
        if cap.provider not in configured_providers or not _billing_allowed(cap.provider, cap.model_id):
            continue
        if cap.provider in discovered_ok and cap.model_id not in avail.get(cap.provider, set()):
            continue  # provider confirmed it doesn't offer this model
        known.append({
            "litellm_id": cap.litellm_id, "provider": cap.provider, "model_id": cap.model_id,
            "api_base": cap.api_base or base_urls.get(cap.litellm_id), "context_window": cap.context_window,
            "supports_tools": cap.supports_tools, "supports_streaming": cap.supports_streaming,
            "supports_vision": cap.supports_vision,
            "score": cap.coding_score + cap.reasoning_score,
        })
    seen = {d["litellm_id"] for d in known}

    extra = []
    for d in all_discovered:
        if d["litellm_id"] in seen or d["provider"] not in configured_providers:
            continue
        seen.add(d["litellm_id"])
        if any(x in d["model_id"].lower() for x in _NON_CHAT) or not _billing_allowed(d["provider"], d["model_id"]):
            continue
        extra.append({**d, "score": score_model(d["model_id"])})

    merged = sorted(known + extra, key=lambda d: -d["score"])
    pref = (preferred or "").strip().lower()
    keep, providers = [], set()
    for d in merged:
        if pref and pref in (d["litellm_id"].lower(), d["model_id"].lower()):
            keep.append(d)
    for d in merged:
        if d["provider"] not in providers:
            providers.add(d["provider"])
            if d not in keep:
                keep.append(d)
    keep += [d for d in merged if d not in keep][:max(0, limit - len(keep))]
    merged = sorted(keep, key=lambda d: -d["score"])
    capability_fields = ("context_window", "supports_tools", "supports_streaming", "supports_vision")
    return [
        {
            "litellm_id": d["litellm_id"],
            "provider": d["provider"],
            "model_id": d["model_id"],
            "api_base": d.get("api_base"),
            **{field: d[field] for field in capability_fields if field in d},
        }
        for d in merged
    ]


# Providers known to accept stream_options; elsewhere token counts are estimated.
_STREAM_USAGE = {"OPENAI", "GROQ", "DEEPSEEK", "OPENROUTER", "ANTHROPIC", "GEMINI"}


class RouterPolicy:
    QUALITY = "quality"  # prioritize highest coding_score + reasoning_score
    SPEED = "speed"  # prioritize ULTRA_FAST models (Groq/Cerebras)
    LOCAL_ONLY = "local_only"  # only route to local Ollama
    FALLBACK = "fallback"  # sequential failover across active providers


# Per-minute limits clear within a minute; longer ones are reported instead of waited for.
MAX_LIMIT_WAITS = 2
MAX_LIMIT_WAIT_SECONDS = 60

# Round-robin cursor per provider so load spreads across a user's multiple keys.
_key_cursor: Dict[str, int] = {}


def _rotated_keys(provider: str, configured_keys: dict) -> List[str]:
    """Return this provider's keys, rotated so each request starts on a different key
    (load balancing) while still exposing the full list for 429 failover."""
    keys = configured_keys.get(provider) or configured_keys.get(provider.upper()) or []
    if isinstance(keys, str):
        keys = [keys]
    keys = [k for k in keys if k]
    if not keys:
        return []
    i = _key_cursor.get(provider, 0) % len(keys)
    _key_cursor[provider] = (i + 1) % len(keys)
    return keys[i:] + keys[:i]


def _keys_to_try(model, configured_keys: dict, rejected: set, preferred: Optional[str],
                 errors: List[str], chain: List[Dict[str, Any]]) -> List[Optional[str]]:
    """This model's keys, minus rejected ones and any whose free requests are used up for now."""
    keys = [k for k in (_rotated_keys(model.provider, configured_keys) or [None]) if (model.provider, k) not in rejected]
    back_at = [limits.exhausted(model.provider, model.litellm_id, k) for k in keys]
    if keys and all(back_at):
        wait = max(1, round((min(back_at) - time.time()) / 60))
        when = f"{wait // 60} h {wait % 60} min" if wait >= 60 else f"{wait} min"
        errors.append(f"{model.litellm_id} skipped: its free requests are used up; more in {when}")
        # Say so when the user chose this model; for automatic picks it is just the next best one.
        if preferred and preferred.strip().lower() in (model.litellm_id.lower(), str(getattr(model, "model_id", "")).lower()):
            chain.append({"model": model.litellm_id, "provider": model.provider, "error": errors[-1], "category": usage.SKIPPED})
        return []
    return [k for k, back in zip(keys, back_at) if not back]


async def _note_failure(exc: Exception, model, api_key: Optional[str], waits: List[float]) -> None:
    """Learn from a rate limit: how long it lasts, and whether today's free requests are gone."""
    failure = classify_provider_error(exc)
    if failure.category != "rate_limited":
        return
    if failure.retry_after_seconds is not None:
        waits.append(failure.retry_after_seconds)
    limits.note_headers(model.provider, model.litellm_id, api_key, exc)
    if model.provider.upper() == "OPENROUTER" and api_key:
        await limits.refresh_openrouter(api_key, force=True)


def _is_rate_limit(exc) -> bool:
    return classify_provider_error(exc).category == "rate_limited"


async def _provider_request_with_retry(kwargs, *, provider: str, model: str, api_key: Optional[str], max_attempts: int = 3,
                                  spare_key: bool = False):
    """Retry only transient request-establishment failures; cancellation always propagates."""
    import asyncio
    for attempt in range(1, max_attempts + 1):
        try:
            return await litellm.acompletion(**kwargs)
        except Exception as exc:
            failure = classify_provider_error(exc)
            provider_health.record_failure(provider, model, failure)
            if not failure.retryable or attempt >= max_attempts or (spare_key and failure.category == "rate_limited"):
                raise
            if (failure.retry_after_seconds or 0) > MAX_RETRY_DELAY:
                raise  # asking again sooner would only fail; let another model answer
            delay = retry_delay(failure, attempt)
            logger.warning("[ModelRouter] transient %s from %s; retry %s/%s in %.2fs",
                           failure.category, model, attempt, max_attempts - 1, delay)
            await asyncio.sleep(delay)


def _apply_prompt_cache(messages: List[Dict[str, Any]], provider: str) -> List[Dict[str, Any]]:
    """Mark the large, stable leading block as cacheable where the provider supports
    explicit cache breakpoints (Anthropic). Other providers cache a stable prefix
    automatically, which the caller enables by putting stable content first."""
    if provider and provider.upper() == "ANTHROPIC" and messages and isinstance(messages[0].get("content"), str):
        out = [dict(m) for m in messages]
        out[0]["content"] = [{"type": "text", "text": messages[0]["content"], "cache_control": {"type": "ephemeral"}}]
        return out
    return messages


class ModelRouter:
    """Intelligent Model Selection and Fallback Engine."""

    def __init__(self):
        self.fallback_history: List[Dict[str, Any]] = []

    def get_candidate_models(
        self,
        policy: str = RouterPolicy.QUALITY,
        requires_tools: bool = True,
        configured_providers: Optional[List[str]] = None,
    ) -> List[ModelCapability]:
        """Rank and return candidate models based on user constraints and active keys."""
        candidates = list(MODEL_REGISTRY.values())

        # Filter by tool requirements
        if requires_tools:
            candidates = [m for m in candidates if m.supports_tools]

        # Filter by configured provider accounts if provided
        if configured_providers:
            allowed = set(p.upper() for p in configured_providers)
            candidates = [m for m in candidates if m.provider.upper() in allowed]

        if policy == RouterPolicy.LOCAL_ONLY:
            return [m for m in candidates if m.provider == "OLLAMA"]

        if policy == RouterPolicy.SPEED:
            # Sort by speed priority
            order = {"ULTRA_FAST": 0, "FAST": 1, "BALANCED": 2, "DEEP_THINKING": 3}
            candidates.sort(key=lambda m: (order.get(m.speed_tier, 9), -m.coding_score))
        else:
            # Default to Quality prioritized
            candidates.sort(key=lambda m: (m.coding_score + m.reasoning_score), reverse=True)

        return candidates

    def _resolve_candidates(
        self,
        *,
        policy: str,
        requires_tools: bool,
        configured_keys: Dict[str, Any],
        candidates: Optional[List[Any]],
        local_only: bool,
        allowed_providers: Optional[List[str]],
        preferred_model: Optional[str],
    ) -> tuple[List[Any], Optional[str]]:
        """Filter candidates by privacy mode, provider allowlist, and preferred model.

        Never allows fallback to escape ``local_only`` or ``allowed_providers``.
        """
        active_providers = [p.upper() for p in configured_keys.keys() if p]
        effective_allowlist = (
            [p.upper() for p in allowed_providers if p]
            if allowed_providers
            else (active_providers if (active_providers and not local_only) else None)
        )

        if candidates is None and not effective_allowlist and not local_only:
            # Never guess: the built-in list would send the user's code to providers they did not add.
            return [], "No model provider is set up. Add one in Models."

        resolved = list(candidates) if candidates is not None else self.get_candidate_models(
            policy=RouterPolicy.LOCAL_ONLY if local_only else policy,
            requires_tools=requires_tools,
            configured_providers=effective_allowlist,
        )
        billable = resolved
        resolved = [c for c in resolved if _billing_allowed(getattr(c, "provider", ""), getattr(c, "model_id", ""))]
        if billable and not resolved:
            return [], "OpenRouter is set to free models only and none is available right now. Try again later, or change that in Models."

        if local_only:
            resolved = [c for c in resolved if str(getattr(c, "provider", "")).upper() == "OLLAMA"]
            # A non-empty candidate list containing only cloud entries can arise when
            # callers provide unfiltered candidates. Keep Local-Only safe by using the
            # curated Ollama registry in that case. An empty discovery result is different:
            # fail clearly instead of silently selecting a stale default.
            if not resolved and candidates:
                resolved = [m for m in MODEL_REGISTRY.values() if m.provider == "OLLAMA"]
            if not resolved:
                return [], "Local-Only mode: no installed Ollama model was discovered. Check that Ollama is running and the provider URL is reachable."

        if effective_allowlist is not None:
            allowed_set = set(effective_allowlist)
            resolved = [c for c in resolved if str(getattr(c, "provider", "")).upper() in allowed_set]
            if not resolved:
                return [], f"No candidate models match allowed providers: {', '.join(sorted(allowed_set))}."

        if requires_tools:
            # Dropping the tools silently would give a chat answer that edits nothing.
            resolved = [c for c in resolved if getattr(c, "supports_tools", True)]
            if not resolved:
                return [], "None of the available models supports tool calling, which this task needs."

        # Recently failing models go last (still tried if nothing else works).
        resolved.sort(key=lambda c: provider_health.cooling_down(c.provider, c.litellm_id))

        if preferred_model:
            pref = preferred_model.strip().lower()
            matching = [
                c for c in resolved
                if str(getattr(c, "litellm_id", "")).lower() == pref
                or str(getattr(c, "model_id", "")).lower() == pref
            ]
            if local_only and not matching:
                return [], f"Selected local model '{preferred_model}' is not installed or was not discovered. Refresh model discovery or select an installed Ollama model."
            others = [c for c in resolved if c not in matching]
            resolved = matching + others

        return resolved, None

    async def _collect_streamed_completion(
        self,
        stream_response: Any,
        on_delta=None,
    ) -> Any:
        """Consume a LiteLLM streaming response, emitting text deltas live while
        reassembling both assistant content and any streamed tool_calls."""
        from types import SimpleNamespace

        content_parts: List[str] = []
        stream_usage = None
        tool_calls_by_idx: Dict[int, Dict[str, Any]] = {}

        async for chunk in stream_response:
            stream_usage = getattr(chunk, "usage", None) or stream_usage
            choices = getattr(chunk, "choices", None) or []
            if not choices:
                continue
            delta = getattr(choices[0], "delta", None)
            if delta is None:
                continue

            text_piece = getattr(delta, "content", None)
            if text_piece:
                content_parts.append(text_piece)
                if on_delta is not None:
                    try:
                        await on_delta(text_piece)
                    except Exception:
                        pass

            delta_tcs = getattr(delta, "tool_calls", None) or []
            for tc in delta_tcs:
                idx = getattr(tc, "index", None)
                if idx is None:
                    idx = len(tool_calls_by_idx)
                held = tool_calls_by_idx.get(idx)
                if held and held["id"] and getattr(tc, "id", None) not in (None, "", held["id"]):
                    idx = max(tool_calls_by_idx) + 1  # Ollama sends several calls that are all numbered 0
                entry = tool_calls_by_idx.setdefault(
                    idx,
                    {"id": "", "type": "function", "name": "", "arguments": ""},
                )
                tc_id = getattr(tc, "id", None)
                if tc_id:
                    entry["id"] = tc_id
                fn = getattr(tc, "function", None)
                if fn is not None:
                    fn_name = getattr(fn, "name", None)
                    if fn_name:
                        entry["name"] += fn_name
                    fn_args = getattr(fn, "arguments", None)
                    if fn_args:
                        entry["arguments"] += fn_args

        assembled_tcs = []
        for idx in sorted(tool_calls_by_idx.keys()):
            item = tool_calls_by_idx[idx]
            if not item["name"]:
                continue
            assembled_tcs.append(
                SimpleNamespace(
                    id=item["id"] or f"call_{idx}",
                    type="function",
                    function=SimpleNamespace(
                        name=item["name"],
                        arguments=item["arguments"] or "{}",
                    ),
                )
            )

        msg = SimpleNamespace(
            content="".join(content_parts),
            tool_calls=assembled_tcs or None,
        )
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)], usage=stream_usage)

    async def execute_completion(self, messages: List[Dict[str, Any]], *args, **kwargs) -> Dict[str, Any]:
        """Run a completion (see `_execute`) and record its usage."""
        return await self._patiently(self._execute, messages, *args, **kwargs)

    async def stream_completion(self, messages: List[Dict[str, Any]], *args, **kwargs) -> Dict[str, Any]:
        """Stream a completion (see `_stream`) and record its usage."""
        return await self._patiently(self._stream, messages, *args, **kwargs)

    async def _patiently(self, call, messages, *args, **kwargs) -> Dict[str, Any]:
        """Free tiers limit requests per minute. If every model says "try again shortly", wait instead of
        failing the task. Nothing was shown yet in that case, so asking again cannot repeat output."""
        for attempt in range(MAX_LIMIT_WAITS + 1):
            result = await call(messages, *args, **kwargs)
            await usage.record(result, messages)
            wait = result.get("retry_in")
            if result["success"] or wait is None or wait > MAX_LIMIT_WAIT_SECONDS or attempt == MAX_LIMIT_WAITS:
                break
            await usage.announce_wait(round(wait) + 1)
            await asyncio.sleep(wait + 1)
        return result

    async def _execute(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        policy: str = RouterPolicy.QUALITY,
        configured_keys: Optional[Dict[str, str]] = None,
        stream: bool = False,
        on_delta=None,
        candidates: Optional[List[Any]] = None,
        local_only: bool = False,
        allowed_providers: Optional[List[str]] = None,
        preferred_model: Optional[str] = None,
        max_context_chars: Optional[int] = None,
        strict_model: bool = False,
    ) -> Dict[str, Any]:
        """Execute completion; strict_model prevents silent substitution for a pinned model."""
        configured_keys = configured_keys or {}
        effective_local = local_only or policy == RouterPolicy.LOCAL_ONLY
        candidates, resolve_err = self._resolve_candidates(
            policy=policy,
            requires_tools=bool(tools),
            configured_keys=configured_keys,
            candidates=candidates,
            local_only=effective_local,
            allowed_providers=allowed_providers,
            preferred_model=preferred_model,
        )
        if resolve_err:
            return {
                "success": False,
                "error": resolve_err,
                "fallback_attempts": 0,
                "fallback_chain": [],
            }

        if strict_model:
            pinned = [m for m in candidates if preferred_model and (
                str(getattr(m, "litellm_id", "")).lower() == preferred_model.strip().lower()
                or str(getattr(m, "model_id", "")).lower() == preferred_model.strip().lower()
            )]
            if not pinned:
                return {"success": False, "error": f"Strict model pin could not resolve: {preferred_model or '(not specified)'}.", "fallback_attempts": 0, "fallback_chain": []}
            candidates = pinned[:1]

        try:
            bounded_messages = _apply_context_budget(messages, max_context_chars)
        except ContextBudgetError as exc:
            return {
                "success": False,
                "error": str(exc),
                "fallback_attempts": 0,
                "fallback_chain": [],
            }
        errors: List[str] = []
        fallback_chain: List[Dict[str, Any]] = []
        want_stream = bool(stream or on_delta is not None)

        rejected_keys: set = set()
        waits: List[float] = []
        for model in candidates:
            keys = _keys_to_try(model, configured_keys, rejected_keys, preferred_model, errors, fallback_chain)
            msgs = _apply_prompt_cache(bounded_messages, model.provider)
            for ki, api_key in enumerate(keys):
                kwargs: Dict[str, Any] = {"model": model.litellm_id, "messages": msgs, "stream": want_stream}
                if want_stream and model.provider in _STREAM_USAGE:
                    kwargs["stream_options"] = {"include_usage": True}
                if api_key:
                    kwargs["api_key"] = api_key
                if getattr(model, "api_base", None):
                    kwargs["api_base"] = model.api_base
                if tools and model.supports_tools:
                    kwargs["tools"] = tools
                    kwargs["tool_choice"] = "auto"
                stream_consumption_started = False
                try:
                    start_time = time.time()
                    logger.info(f"[ModelRouter] Attempting {model.litellm_id} (key {ki + 1}/{len(keys)}, stream={want_stream})")
                    raw_response = await _provider_request_with_retry(kwargs, provider=model.provider, model=model.litellm_id, api_key=api_key, spare_key=ki + 1 < len(keys))
                    limits.note_headers(model.provider, model.litellm_id, api_key, raw_response)
                    if want_stream and on_delta is not None and hasattr(raw_response, "__aiter__"):
                        stream_consumption_started = True
                        response = await self._collect_streamed_completion(raw_response, on_delta=on_delta)
                    else:
                        response = raw_response
                    provider_health.record_success(model.provider, model.litellm_id, (time.time() - start_time) * 1000)
                    limits.spend(model.provider, model.litellm_id, api_key)
                    return {
                        "success": True,
                        "response": response,
                        "model_used": model.litellm_id,
                        "provider": model.provider,
                        "latency_ms": (time.time() - start_time) * 1000,
                        "fallback_attempts": len(errors),
                        "fallback_chain": fallback_chain,
                    }
                except Exception as exc:
                    if stream_consumption_started:
                        safe_err = _redact_router_error(exc, api_key)
                        failure = classify_provider_error(exc)
                        provider_health.record_failure(model.provider, model.litellm_id, failure)
                        errors.append(f"{model.litellm_id} stream interrupted: {safe_err}")
                        fallback_chain.append({"model": model.litellm_id, "provider": model.provider, "error": safe_err,
                                               "category": classify_provider_error(exc).category})
                        self.fallback_history.append({"timestamp": time.time(), "model": model.litellm_id, "error": safe_err})
                        return {
                            "success": False,
                            "error": f"Streaming was interrupted after output began; fallback was stopped to prevent duplicate output: {safe_err}",
                            "fallback_attempts": len(errors),
                            "fallback_chain": fallback_chain,
                        }
                    # A non-stream retry is safe only when stream establishment itself failed.
                    if want_stream and tools and not _is_rate_limit(exc):
                        try:
                            non_stream_kwargs = {**kwargs, "stream": False}
                            non_stream_kwargs.pop("stream_options", None)
                            start_time = time.time()
                            response = await _provider_request_with_retry(
                                non_stream_kwargs,
                                provider=model.provider,
                                model=model.litellm_id,
                                api_key=api_key,
                            )
                            provider_health.record_success(model.provider, model.litellm_id, (time.time() - start_time) * 1000)
                            limits.spend(model.provider, model.litellm_id, api_key)
                            return {
                                "success": True,
                                "response": response,
                                "model_used": model.litellm_id,
                                "provider": model.provider,
                                "latency_ms": (time.time() - start_time) * 1000,
                                "fallback_attempts": len(errors),
                                "fallback_chain": fallback_chain,
                            }
                        except Exception as fallback_exc:
                            exc = fallback_exc
                    safe_err = _redact_router_error(exc, api_key)
                    if classify_provider_error(exc).status_code == 401:
                        rejected_keys.add((model.provider, api_key))
                    errors.append(f"{model.litellm_id} failed: {safe_err}")
                    fallback_chain.append({"model": model.litellm_id, "provider": model.provider, "error": safe_err,
                                               "category": classify_provider_error(exc).category})
                    self.fallback_history.append({"timestamp": time.time(), "model": model.litellm_id, "error": safe_err})
                    await _note_failure(exc, model, api_key, waits)
                    if _is_rate_limit(exc) and ki + 1 < len(keys):
                        logger.warning(f"[ModelRouter] {model.litellm_id} rate-limited; rotating to next key")
                        continue
                    continue

        return {
            "success": False,
            "error": f"All candidate models failed in fallback chain: {'; '.join(errors)}",
            "retry_in": min(waits, default=None),
            "fallback_attempts": len(errors),
            "fallback_chain": fallback_chain,
        }

    async def _stream(
        self,
        messages: List[Dict[str, Any]],
        policy: str = RouterPolicy.QUALITY,
        configured_keys: Optional[Dict[str, str]] = None,
        on_delta=None,
        candidates: Optional[List[Any]] = None,
        local_only: bool = False,
        allowed_providers: Optional[List[str]] = None,
        preferred_model: Optional[str] = None,
        max_context_chars: Optional[int] = None,
        strict_model: bool = False,
    ) -> Dict[str, Any]:
        """Stream tokens with explicit strict model pinning and provider reliability rules."""
        configured_keys = configured_keys or {}
        effective_local = local_only or policy == RouterPolicy.LOCAL_ONLY
        candidates, resolve_err = self._resolve_candidates(
            policy=policy,
            requires_tools=False,
            configured_keys=configured_keys,
            candidates=candidates,
            local_only=effective_local,
            allowed_providers=allowed_providers,
            preferred_model=preferred_model,
        )
        if resolve_err:
            return {
                "success": False,
                "error": resolve_err,
                "fallback_attempts": 0,
                "fallback_chain": [],
            }

        if strict_model:
            pinned = [m for m in candidates if preferred_model and (
                str(getattr(m, "litellm_id", "")).lower() == preferred_model.strip().lower()
                or str(getattr(m, "model_id", "")).lower() == preferred_model.strip().lower()
            )]
            if not pinned:
                return {"success": False, "error": f"Strict model pin could not resolve: {preferred_model or '(not specified)'}.", "fallback_attempts": 0, "fallback_chain": []}
            candidates = pinned[:1]

        try:
            bounded_messages = _apply_context_budget(messages, max_context_chars)
        except ContextBudgetError as exc:
            return {
                "success": False,
                "error": str(exc),
                "fallback_attempts": 0,
                "fallback_chain": [],
            }
        errors: List[str] = []
        fallback_chain: List[Dict[str, Any]] = []
        rejected_keys: set = set()
        waits: List[float] = []
        for model in candidates:
            keys = _keys_to_try(model, configured_keys, rejected_keys, preferred_model, errors, fallback_chain)
            msgs = _apply_prompt_cache(bounded_messages, model.provider)
            for ki, api_key in enumerate(keys):
                kwargs: Dict[str, Any] = {"model": model.litellm_id, "messages": msgs, "stream": True}
                if model.provider in _STREAM_USAGE:
                    kwargs["stream_options"] = {"include_usage": True}
                if api_key:
                    kwargs["api_key"] = api_key
                if getattr(model, "api_base", None):
                    kwargs["api_base"] = model.api_base
                stream_consumption_started = False
                try:
                    start_time = time.time()
                    logger.info(f"[ModelRouter] Streaming {model.litellm_id} (key {ki + 1}/{len(keys)})")
                    response = await _provider_request_with_retry(kwargs, provider=model.provider, model=model.litellm_id, api_key=api_key, spare_key=ki + 1 < len(keys))
                    limits.note_headers(model.provider, model.litellm_id, api_key, response)
                    full = ""
                    stream_usage = None
                    stream_consumption_started = True
                    async for chunk in response:
                        stream_usage = getattr(chunk, "usage", None) or stream_usage
                        try:
                            delta = chunk.choices[0].delta.content or ""
                        except Exception:
                            delta = ""
                        if delta:
                            full += delta
                            if on_delta is not None:
                                await on_delta(delta)
                    provider_health.record_success(model.provider, model.litellm_id, (time.time() - start_time) * 1000)
                    limits.spend(model.provider, model.litellm_id, api_key)
                    return {
                        "success": True,
                        "text": full,
                        "usage": stream_usage,
                        "model_used": model.litellm_id,
                        "provider": model.provider,
                        "latency_ms": (time.time() - start_time) * 1000,
                        "fallback_attempts": len(errors),
                        "fallback_chain": fallback_chain,
                    }
                except Exception as exc:
                    safe_err = _redact_router_error(exc, api_key)
                    if classify_provider_error(exc).status_code == 401:
                        rejected_keys.add((model.provider, api_key))
                    errors.append(f"{model.litellm_id} failed: {safe_err}")
                    fallback_chain.append({"model": model.litellm_id, "provider": model.provider, "error": safe_err,
                                               "category": classify_provider_error(exc).category})
                    self.fallback_history.append({"timestamp": time.time(), "model": model.litellm_id, "error": safe_err})
                    if stream_consumption_started:
                        provider_health.record_failure(model.provider, model.litellm_id, classify_provider_error(exc))
                        return {
                            "success": False,
                            "error": f"Streaming was interrupted after output began; fallback was stopped to prevent duplicate output: {safe_err}",
                            "fallback_attempts": len(errors),
                            "fallback_chain": fallback_chain,
                        }
                    await _note_failure(exc, model, api_key, waits)
                    if _is_rate_limit(exc) and ki + 1 < len(keys):
                        logger.warning(f"[ModelRouter] {model.litellm_id} rate-limited; rotating key")
                        continue
                    continue

        return {
            "success": False,
            "error": f"All candidate models failed in fallback chain: {'; '.join(errors)}",
            "retry_in": min(waits, default=None),
            "fallback_attempts": len(errors),
            "fallback_chain": fallback_chain,
        }


# Global Singleton Router
model_router = ModelRouter()
