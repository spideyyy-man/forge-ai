"""Provider management routes."""
import asyncio
from datetime import datetime, timezone
import re
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from uuid import UUID
import httpx
import time

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.security import encrypt_api_key, decrypt_api_key
from app.models.user import User
from app.models.provider import ProviderAccount, ModelEntry
from app.schemas.provider import ProviderCreate, ProviderResponse, ProviderUpdate, ModelEntryResponse, ProviderTestResult

router = APIRouter()

_KEY_QUERY_RE = re.compile(r"([?&](?:key|api_key|token)=)[^&\s'\"]+", re.IGNORECASE)
_BEARER_RE = re.compile(r"(Bearer\s+)[^\s'\"]+", re.IGNORECASE)


def _sanitize_provider_error(exc: Exception, secret: str = "") -> str:
    """Produce a safe, user-readable provider validation error with all secrets redacted."""
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code in (401, 403):
            msg = f"Authentication failed (HTTP {code}). Check that your API key is valid and active."
        elif code == 429:
            msg = "Provider rate limit reached (HTTP 429). Try again shortly or check your quota."
        elif code == 404:
            msg = "Provider endpoint not found (HTTP 404). Check the configured base URL."
        else:
            msg = f"Provider returned HTTP {code}."
    elif isinstance(exc, httpx.ConnectError):
        msg = "Could not connect to provider endpoint. Check network connectivity or base URL."
    elif isinstance(exc, (httpx.TimeoutException, TimeoutError)):
        msg = "Provider validation timed out. Check the server's network and try again."
    else:
        msg = str(exc) or "Provider validation failed."

    if secret and len(secret) >= 4:
        msg = msg.replace(secret, "[REDACTED]")
    msg = _KEY_QUERY_RE.sub(r"\1[REDACTED]", msg)
    msg = _BEARER_RE.sub(r"\1[REDACTED]", msg)
    return msg


@router.post("/", response_model=ProviderResponse, status_code=status.HTTP_201_CREATED)
async def create_provider(
    data: ProviderCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Add a model provider."""
    encrypted = encrypt_api_key(data.api_key.strip()) if (data.api_key and data.api_key.strip()) else None
    default_base = (
        "http://localhost:11434" if data.provider_type == "OLLAMA" and not data.base_url
        else "https://inference.dahl.global/v1" if data.provider_type == "DAHL" and not data.base_url
        else data.base_url
    )
    provider = ProviderAccount(
        user_id=current_user.id,
        provider_type=data.provider_type,
        display_name=data.display_name,
        encrypted_api_key=encrypted,
        base_url=default_base,
        settings=data.settings or {},
    )
    db.add(provider)
    await db.commit()
    await db.refresh(provider)
    return provider


@router.get("/", response_model=list[ProviderResponse])
async def list_providers(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List user's providers."""
    result = await db.execute(select(ProviderAccount).where(ProviderAccount.user_id == current_user.id))
    return result.scalars().all()


@router.get("/available-models")
async def list_available_models(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Discover chat-capable models across the current user's enabled providers."""
    import asyncio
    from app.providers.discovery import discover_models
    from app.providers.router import assemble_candidates, set_free_only

    DB_TO_REGISTRY = {"GOOGLE": "GEMINI", "NVIDIA": "NVIDIA_NIM"}
    result = await db.execute(
        select(ProviderAccount).where(
            ProviderAccount.user_id == current_user.id,
            ProviderAccount.is_enabled == True,
        )
    )
    providers = result.scalars().all()
    if not providers:
        return {"models": []}
    set_free_only(providers)

    metas = []
    configured_providers = set()
    display_by_reg: dict[str, str] = {}
    for p in providers:
        db_type = str(getattr(p.provider_type, "value", p.provider_type)).upper()
        reg_name = DB_TO_REGISTRY.get(db_type, db_type)
        key = ""
        if db_type != "OLLAMA":
            if not p.encrypted_api_key:
                continue
            try:
                key = decrypt_api_key(p.encrypted_api_key)
            except Exception:
                continue
        configured_providers.add(reg_name)
        display_by_reg[reg_name] = p.display_name or reg_name
        metas.append((db_type, reg_name, key, getattr(p, "base_url", None)))

    if not metas:
        return {"models": []}

    results = await asyncio.gather(
        *[discover_models(dbt, key, burl) for (dbt, reg, key, burl) in metas],
        return_exceptions=True,
    )
    avail: dict[str, set[str]] = {}
    discovered_ok: set[str] = set()
    all_discovered: list[dict] = []
    for (dbt, reg, key, burl), res in zip(metas, results):
        if isinstance(res, Exception) or not res:
            continue
        discovered_ok.add(reg)
        avail.setdefault(reg, set())
        for item in res:
            avail[reg].add(item["model_id"])
            all_discovered.append(item)

    candidates = assemble_candidates(configured_providers, avail, discovered_ok, all_discovered, limit=40)
    return {
        "models": [
            {
                "model_id": c["model_id"],
                "litellm_id": c["litellm_id"],
                "provider": c["provider"],
                "provider_label": display_by_reg.get(c["provider"], c["provider"]),
                "context_window": c.get("context_window", 128000),
                "supports_tools": c.get("supports_tools", True),
                "supports_streaming": c.get("supports_streaming", True),
                "supports_vision": c.get("supports_vision", False),
            }
            for c in candidates
        ]
    }


@router.get("/{provider_id}", response_model=ProviderResponse)
async def get_provider(
    provider_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get provider details."""
    result = await db.execute(
        select(ProviderAccount).where(
            ProviderAccount.id == provider_id,
            ProviderAccount.user_id == current_user.id,
        )
    )
    provider = result.scalar_one_or_none()
    if not provider:
        raise HTTPException(status_code=404, detail="Provider not found")
    return provider


@router.patch("/{provider_id}", response_model=ProviderResponse)
async def update_provider(
    provider_id: UUID,
    data: ProviderUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update provider."""
    result = await db.execute(
        select(ProviderAccount).where(
            ProviderAccount.id == provider_id,
            ProviderAccount.user_id == current_user.id,
        )
    )
    provider = result.scalar_one_or_none()
    if not provider:
        raise HTTPException(status_code=404, detail="Provider not found")

    update_data = data.model_dump(exclude_unset=True)
    new_key = (update_data.pop("api_key", None) or "").strip()
    new_url = (update_data.get("base_url") or "").rstrip("/")
    url_changed = "base_url" in update_data and new_url != (provider.base_url or "").rstrip("/")
    # A stored key is bound to its endpoint: otherwise a stolen session could point it
    # at another server and receive the key.
    if url_changed and new_url and provider.encrypted_api_key and not new_key:
        raise HTTPException(status_code=400, detail="Enter the API key again to change the endpoint URL.")
    if new_key:
        update_data["encrypted_api_key"] = encrypt_api_key(new_key)
    if new_key or url_changed:
        provider.is_validated = False
        provider.last_validated_at = None

    for field, value in update_data.items():
        setattr(provider, field, value)

    await db.commit()
    await db.refresh(provider)
    return provider


@router.delete("/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_provider(
    provider_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a provider."""
    result = await db.execute(
        select(ProviderAccount).where(
            ProviderAccount.id == provider_id,
            ProviderAccount.user_id == current_user.id,
        )
    )
    provider = result.scalar_one_or_none()
    if not provider:
        raise HTTPException(status_code=404, detail="Provider not found")
    await db.delete(provider)
    await db.commit()


@router.post("/{provider_id}/test", response_model=ProviderTestResult)
async def test_provider(
    provider_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Test provider connection with actual HTTP check."""
    result = await db.execute(
        select(ProviderAccount).where(
            ProviderAccount.id == provider_id,
            ProviderAccount.user_id == current_user.id,
        )
    )
    provider = result.scalar_one_or_none()
    if not provider:
        raise HTTPException(status_code=404, detail="Provider not found")

    api_key = ""
    try:
        start = time.time()
        api_key = decrypt_api_key(provider.encrypted_api_key) if provider.encrypted_api_key else ""
        ptype = str(getattr(provider.provider_type, "value", provider.provider_type)).lower()
        base_url = (provider.base_url or "").rstrip("/") or None
        if base_url and (
            "ollama" in ptype or "nvidia" in ptype or "nim" in ptype
            or "dahl" in ptype
            or not any(name in ptype for name in ("gemini", "google", "anthropic", "groq", "openrouter", "github"))
        ):
            from app.providers.url_security import validate_provider_url
            base_url = await validate_provider_url(base_url, ptype.upper())

        # httpx's timeout is per read, so a trickling response needs an overall deadline too.
        async with asyncio.timeout(30), httpx.AsyncClient(timeout=10.0, follow_redirects=False, trust_env=False) as client:
            if "ollama" in ptype:
                url = base_url or "http://localhost:11434"
                resp = await client.get(f"{url}/api/tags")
                resp.raise_for_status()
                data = resp.json()
                models = data.get("models", [])
            elif "gemini" in ptype or "google" in ptype:
                # Pass Gemini API key via header so it never appears in URLs or logs.
                resp = await client.get(
                    "https://generativelanguage.googleapis.com/v1beta/models",
                    headers={"x-goog-api-key": api_key},
                )
                resp.raise_for_status()
                data = resp.json()
                models = data.get("models", [])
            elif "anthropic" in ptype:
                headers = {
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                }
                resp = await client.get("https://api.anthropic.com/v1/models", headers=headers)
                resp.raise_for_status()
                data = resp.json()
                models = data.get("data", [])
            elif "groq" in ptype:
                headers = {"Authorization": f"Bearer {api_key}"}
                resp = await client.get("https://api.groq.com/openai/v1/models", headers=headers)
                resp.raise_for_status()
                data = resp.json()
                models = data.get("data", [])
            elif "openrouter" in ptype:
                headers = {"Authorization": f"Bearer {api_key}"}
                # /models is public (a bad key passes it) and large; /key checks the key itself.
                resp = await client.get("https://openrouter.ai/api/v1/key", headers=headers)
                resp.raise_for_status()
                models = None
            elif "nvidia" in ptype or "nim" in ptype:
                url = base_url or "https://integrate.api.nvidia.com/v1"
                headers = {"Authorization": f"Bearer {api_key}"}
                resp = await client.get(f"{url}/models", headers=headers)
                resp.raise_for_status()
                data = resp.json()
                models = data.get("data", [])
            elif "github" in ptype:
                headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
                resp = await client.get("https://models.github.ai/catalog/models", headers=headers)
                resp.raise_for_status()
                data = resp.json()
                models = data if isinstance(data, list) else data.get("data", [])
            elif "dahl" in ptype:
                url = base_url or "https://inference.dahl.global/v1"
                resp = await client.get(f"{url}/models", headers={"Authorization": f"Bearer {api_key}"})
                resp.raise_for_status()
                models = resp.json().get("data", [])
            else:
                _bases = {
                    "sambanova": "https://api.sambanova.ai/v1",
                    "cohere": "https://api.cohere.com/compatibility/v1",
                    "deepseek": "https://api.deepseek.com/v1",
                    "mistral": "https://api.mistral.ai/v1",
                    "cerebras": "https://api.cerebras.ai/v1",
                }
                url = base_url or _bases.get(ptype) or "https://api.openai.com/v1"
                headers = {"Authorization": f"Bearer {api_key}"}
                resp = await client.get(f"{url}/models", headers=headers)
                resp.raise_for_status()
                data = resp.json()
                models = data.get("data", [])

            latency = (time.time() - start) * 1000
            provider.is_validated = True
            provider.last_validated_at = datetime.now(timezone.utc)
            await db.commit()
            return ProviderTestResult(success=True, latency_ms=latency, models_found=None if models is None else len(models))

    except Exception as e:
        provider.is_validated = False
        await db.commit()
        return ProviderTestResult(success=False, error=_sanitize_provider_error(e, api_key))


@router.get("/{provider_id}/models", response_model=list[ModelEntryResponse])
async def list_provider_models(
    provider_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List models only when the provider belongs to the authenticated user."""
    owned_provider = await db.execute(
        select(ProviderAccount.id).where(
            ProviderAccount.id == provider_id,
            ProviderAccount.user_id == current_user.id,
        )
    )
    if owned_provider.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Provider not found")

    result = await db.execute(
        select(ModelEntry).where(ModelEntry.provider_id == provider_id)
    )
    return result.scalars().all()
