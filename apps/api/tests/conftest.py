
import pytest


@pytest.fixture(autouse=True)
def _fresh_provider_health(monkeypatch):
    """Health cooldowns are process-global; one test's failures must not reorder the next."""
    from app.providers.reliability import provider_health
    monkeypatch.setattr(provider_health, "_items", {})
