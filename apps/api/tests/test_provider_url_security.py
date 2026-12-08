"""Provider URL SSRF guard tests."""
import socket

import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.providers.url_security import validate_provider_url


def _resolve_to(address):
    def fake_getaddrinfo(host, port, family, socktype):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))]
    return fake_getaddrinfo


@pytest.mark.asyncio
async def test_public_https_provider_url_is_allowed(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "ALLOW_PRIVATE_PROVIDER_NETWORKS", False)
    monkeypatch.setattr(socket, "getaddrinfo", _resolve_to("93.184.216.34"))
    assert await validate_provider_url("https://provider.example/v1/", "CUSTOM") == "https://provider.example/v1"


@pytest.mark.asyncio
@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.8", "169.254.169.254", "192.168.1.10", "::1"])
async def test_private_and_metadata_destinations_are_rejected(monkeypatch, address):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "ALLOW_PRIVATE_PROVIDER_NETWORKS", False)
    monkeypatch.setattr(socket, "getaddrinfo", _resolve_to(address))
    with pytest.raises(HTTPException) as exc:
        await validate_provider_url("https://provider.example", "CUSTOM")
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_local_ollama_loopback_is_allowed_only_in_development(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "ALLOW_PRIVATE_PROVIDER_NETWORKS", False)
    assert await validate_provider_url("http://localhost:11434", "OLLAMA") == "http://localhost:11434"

    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    with pytest.raises(HTTPException):
        await validate_provider_url("http://localhost:11434", "OLLAMA")


@pytest.mark.asyncio
async def test_remote_http_url_is_rejected_even_when_host_is_public(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "ALLOW_PRIVATE_PROVIDER_NETWORKS", False)
    monkeypatch.setattr(socket, "getaddrinfo", _resolve_to("93.184.216.34"))
    with pytest.raises(HTTPException):
        await validate_provider_url("http://provider.example", "CUSTOM")


@pytest.mark.asyncio
async def test_private_network_requires_explicit_opt_in(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "ALLOW_PRIVATE_PROVIDER_NETWORKS", True)
    monkeypatch.setattr(socket, "getaddrinfo", _resolve_to("10.0.0.8"))
    assert await validate_provider_url("http://10.0.0.8:8080/v1", "CUSTOM") == "http://10.0.0.8:8080/v1"
