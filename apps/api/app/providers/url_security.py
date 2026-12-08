"""Outbound provider URL validation to reduce server-side request forgery risk."""
import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit

from fastapi import HTTPException

from app.core.config import settings


async def validate_provider_url(url: str, provider_type: str) -> str:
    """Validate a user-supplied provider URL before making any outbound request.

    Public destinations must use HTTPS and resolve exclusively to globally routable
    addresses. Development Ollama may use loopback HTTP for the local daemon. Private
    network access can be explicitly enabled for trusted self-hosted deployments.
    """
    value = (url or "").strip()
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("Only absolute HTTP(S) provider URLs are supported")
        if parsed.username or parsed.password or parsed.fragment:
            raise ValueError("Credentials and fragments are not allowed in provider URLs")
        if parsed.query:
            raise ValueError("Query parameters are not allowed in provider URLs")
        host = parsed.hostname.rstrip(".").lower()
        if host in {"localhost", "localhost.localdomain"} or host.endswith(".localhost"):
            addresses = {ipaddress.ip_address("127.0.0.1")}
        else:
            port = parsed.port or (443 if parsed.scheme == "https" else 80)
            records = await asyncio.to_thread(
                socket.getaddrinfo, host, port, 0, socket.SOCK_STREAM
            )
            addresses = {ipaddress.ip_address(record[4][0].split("%")[0]) for record in records}
        if not addresses:
            raise ValueError("Provider hostname did not resolve")

        allow_private = bool(getattr(settings, "ALLOW_PRIVATE_PROVIDER_NETWORKS", False))
        local_ollama = (
            provider_type.upper() == "OLLAMA"
            and not settings.is_production
            and host in {"localhost", "localhost.localdomain", "127.0.0.1", "::1"}
        )
        if parsed.scheme != "https" and not local_ollama and not allow_private:
            raise ValueError("HTTPS is required for remote provider URLs")
        if not allow_private:
            for address in addresses:
                if local_ollama and address.is_loopback:
                    continue
                if not address.is_global:
                    raise ValueError("Provider URL resolves to a non-public network address")
        return value.rstrip("/")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail="Unsafe or invalid provider URL. Use a public HTTPS endpoint; private networks require explicit server configuration.",
        ) from exc
