"""Free models only: must hold for every way a model can be chosen."""
from types import SimpleNamespace

import pytest

from app.providers import router

PAID = {"litellm_id": "openrouter/x/big", "provider": "OPENROUTER", "model_id": "x/big"}
FREE = {"litellm_id": "openrouter/x/big:free", "provider": "OPENROUTER", "model_id": "x/big:free"}
GROQ = {"litellm_id": "groq/z", "provider": "GROQ", "model_id": "z"}


def account(**settings):
    return SimpleNamespace(provider_type="OPENROUTER", settings=settings)


@pytest.fixture(autouse=True)
def reset():
    yield
    router.set_free_only([])


def pick(candidates, **extra):
    return router.model_router._resolve_candidates(
        policy="quality", requires_tools=False, configured_keys={"OPENROUTER": ["k"], "GROQ": ["k"]},
        candidates=[SimpleNamespace(**c) for c in candidates] if candidates is not None else None,
        local_only=False, allowed_providers=None, preferred_model=extra.get("preferred"))


def test_paid_openrouter_models_are_never_used_even_when_pinned():
    router.set_free_only([account(), account(free_only=True)])
    found, error = pick([PAID, FREE, GROQ], preferred=PAID["litellm_id"])
    assert error is None and {c.model_id for c in found} == {"x/big:free", "z"}
    assert all(c.provider != "OPENROUTER" or c.model_id.endswith(":free") for c in pick(None)[0])
    listed = router.assemble_candidates({"OPENROUTER"}, {}, set(), [PAID, FREE], preferred="x/big")
    assert [c["model_id"] for c in listed] == ["x/big:free"]


def test_nothing_free_is_an_error_not_a_paid_call():
    router.set_free_only([account(free_only=True)])
    found, error = pick([PAID])
    assert found == [] and "free models only" in error


def test_paid_models_stay_available_by_default():
    router.set_free_only([account()])
    assert len(pick([PAID, FREE])[0]) == 2
