"""Live model discovery — query each provider's real model list so the router uses
models the user's keys can actually call (no stale/blocked hardcoded IDs).

FORGE-as-its-own-router (Path B): instead of trusting a fixed registry, we ask each
configured provider "what models do I have?" and route to those. Results are cached
briefly so we don't hit the providers on every task.
"""
import time
import logging
import httpx

logger = logging.getLogger(__name__)

# DB ProviderType -> registry provider name (what ModelCapability.provider uses).
DB_TO_REGISTRY = {"GOOGLE": "GEMINI", "NVIDIA": "NVIDIA_NIM"}

# provider_type (DB, upper) -> how to list its models.
# style: "openai" (GET {url} Bearer -> {data:[{id}]}), "gemini" (x-goog-api-key header),
#        "anthropic" (x-api-key header).  prefix is the litellm model prefix.
_PROVIDERS = {
    "GROQ":       {"url": "https://api.groq.com/openai/v1/models",            "style": "openai",    "prefix": "groq/"},
    "DEEPSEEK":   {"url": "https://api.deepseek.com/models",                  "style": "openai",    "prefix": "deepseek/"},
    "MISTRAL":    {"url": "https://api.mistral.ai/v1/models",                 "style": "openai",    "prefix": "mistral/"},
    "OPENROUTER": {"url": "https://openrouter.ai/api/v1/models",              "style": "openai",    "prefix": "openrouter/"},
    "CEREBRAS":   {"url": "https://api.cerebras.ai/v1/models",                "style": "openai",    "prefix": "cerebras/"},
    "NVIDIA":     {"url": "https://integrate.api.nvidia.com/v1/models",       "style": "openai",    "prefix": "nvidia_nim/"},
    "SAMBANOVA":  {"url": "https://api.sambanova.ai/v1/models",               "style": "openai",    "prefix": "sambanova/"},
    "DAHL":       {"url": "https://inference.dahl.global/v1/models",           "style": "openai",    "prefix": "openai/", "api_base": "https://inference.dahl.global/v1"},
    "GITHUB":     {"url": "https://models.github.ai/catalog/models", "style": "openai", "prefix": "openai/", "api_base": "https://models.github.ai/inference"},
    "OPENAI":     {"url": "https://api.openai.com/v1/models",                 "style": "openai",    "prefix": "openai/"},
    "ANTHROPIC":  {"url": "https://api.anthropic.com/v1/models",              "style": "anthropic", "prefix": "anthropic/"},
    "GOOGLE":     {"url": "https://generativelanguage.googleapis.com/v1beta/models", "style": "gemini", "prefix": "gemini/"},
    "OLLAMA":     {"url": "http://localhost:11434/api/tags", "style": "ollama", "prefix": "ollama/", "models_path": "/api/tags"},
}

_CACHE: dict = {}          # key -> (expires_at, result)
_TTL = 600                 # 10 minutes

_DAHL_MODEL_METADATA = {
    "MiniMaxAI/MiniMax-M2.7": {"context_window": 180_000, "supports_tools": True, "supports_streaming": True, "supports_vision": False},
    "deepseek-ai/DeepSeek-V4-Flash-0731": {"context_window": 400_000, "supports_tools": True, "supports_streaming": True, "supports_vision": False},
    "zai-org/GLM-5.3-Flash": {"context_window": 400_000, "supports_tools": True, "supports_streaming": True, "supports_vision": False},
}


async def discover_models(provider_type: str, api_key: str, base_url: str | None = None) -> list[dict]:
    """Return [{model_id, litellm_id, provider}] for models this key can call. [] on failure."""
    ptype = (provider_type or "").upper()
    cache_key = f"{ptype}:{hash(api_key)}:{base_url or ''}"
    hit = _CACHE.get(cache_key)
    if hit and hit[0] > time.time():
        return hit[1]

    cfg = _PROVIDERS.get(ptype)
    reg_provider = DB_TO_REGISTRY.get(ptype, ptype)

    # Validate user-controlled destinations before any server-side HTTP request.
    # Fixed built-in provider endpoints remain trusted constants.
    if base_url:  # every style: base_url is later handed to LiteLLM as api_base
        from app.providers.url_security import validate_provider_url
        base_url = await validate_provider_url(base_url, ptype)

    # CUSTOM / unknown provider with a base_url: treat as OpenAI-compatible.
    if cfg is None:
        if not base_url:
            return []
        cfg = {"url": base_url.rstrip("/") + "/models", "style": "openai", "prefix": "openai/"}
        reg_provider = "CUSTOM"
    elif base_url and cfg["style"] in ("openai", "ollama"):
        cfg = {**cfg, "url": base_url.rstrip("/") + cfg.get("models_path", "/models")}

    # Fixed api_base for providers whose litellm route needs an explicit endpoint
    # (e.g. GitHub Models, or a user's CUSTOM endpoint).
    ab = cfg.get("api_base") or base_url

    out: list[dict] = []
    try:
        async with httpx.AsyncClient(timeout=15, trust_env=False, follow_redirects=False) as client:
            if cfg["style"] == "ollama":
                resp = await client.get(cfg["url"])
                resp.raise_for_status()
                for m in resp.json().get("models", []):
                    mid = m.get("name")
                    if mid:
                        out.append({"model_id": mid, "litellm_id": cfg["prefix"] + mid, "provider": reg_provider, "api_base": ab})
            elif cfg["style"] == "gemini":
                resp = await client.get(cfg["url"], headers={"x-goog-api-key": api_key})
                resp.raise_for_status()
                for m in resp.json().get("models", []):
                    if "generateContent" in m.get("supportedGenerationMethods", []):
                        mid = m["name"].split("/")[-1]
                        out.append({"model_id": mid, "litellm_id": cfg["prefix"] + mid, "provider": reg_provider, "api_base": ab})
            elif cfg["style"] == "anthropic":
                resp = await client.get(cfg["url"], headers={"x-api-key": api_key, "anthropic-version": "2023-06-01"})
                resp.raise_for_status()
                for m in resp.json().get("data", []):
                    mid = m.get("id")
                    if mid:
                        out.append({"model_id": mid, "litellm_id": cfg["prefix"] + mid, "provider": reg_provider, "api_base": ab})
            else:  # openai-compatible (tolerant: accepts {"data":[...]} or a bare list)
                resp = await client.get(cfg["url"], headers={"Authorization": f"Bearer {api_key}"})
                resp.raise_for_status()
                js = resp.json()
                items = js.get("data", js) if isinstance(js, dict) else js
                for m in (items or []):
                    mid = m.get("id") or m.get("name") if isinstance(m, dict) else None
                    if mid:
                        metadata = _DAHL_MODEL_METADATA.get(mid, {}) if ptype == "DAHL" else {}
                        out.append({"model_id": mid, "litellm_id": cfg["prefix"] + mid, "provider": reg_provider, "api_base": ab, **metadata})
    except Exception as e:
        logger.info("Model discovery failed for %s: %s", ptype, str(e)[:120])
        out = []

    _CACHE[cache_key] = (time.time() + _TTL, out)
    return out
