"""A stored provider key is bound to its endpoint and only ever exposed as a short hint."""

from tests.test_provider_validation import provider_env  # noqa: F401  (fixture)
from fastapi.testclient import TestClient

import app.main as main_mod

KEY = "sk-test-abcdefgh-1234"


def test_key_binding_and_hint(provider_env):
    client = TestClient(main_mod.app)
    h = provider_env["headers"]
    created = client.post("/api/providers/", headers=h, json={
        "provider_type": "CUSTOM", "display_name": "Mine", "api_key": KEY, "base_url": "https://a.example/v1",
    }).json()
    assert created["has_api_key"] is True and created["key_hint"] == "1234"
    assert KEY not in str(created)
    url = f"/api/providers/{created['id']}"

    moved = client.patch(url, headers=h, json={"base_url": "https://attacker.example/v1"})
    assert moved.status_code == 400
    assert client.get(url, headers=h).json()["base_url"] == "https://a.example/v1"

    assert client.patch(url, headers=h, json={"base_url": "https://a.example/v1/", "is_enabled": False}).status_code == 200
    moved = client.patch(url, headers=h, json={"base_url": "https://b.example/v1", "api_key": "sk-test-zzzzzzzz-9999"}).json()
    assert moved["base_url"] == "https://b.example/v1" and moved["key_hint"] == "9999"
    assert moved["is_validated"] is False
