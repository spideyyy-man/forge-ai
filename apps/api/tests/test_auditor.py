"""The auditor's diff, verdict parsing and model choice."""
from types import SimpleNamespace

from app.agents.auditor import build_diff, independent_first, parse_verdict


def test_diff_compares_against_the_state_before_the_run():
    undo = [{"path": "a.py", "old_content": "one\n", "was_created": False},
            {"path": "a.py", "old_content": "two\n", "was_created": False},
            {"path": "gone.py", "old_content": "", "was_created": True}]
    diff = build_diff(undo, {"a.py": "three\n", "gone.py": None})
    assert "-one" in diff and "+three" in diff and "-two" not in diff
    assert "not reviewed" in diff


def test_only_a_clear_verdict_counts():
    good = parse_verdict('Sure:\n```json\n{"verdict":"changes_needed","findings":[{"file":"a","issue":"b"}]}\n```')
    assert good["findings"] == [{"file": "a", "issue": "b"}]
    assert parse_verdict("looks fine to me") is None
    assert parse_verdict('{"verdict":"approved"}') is None


def test_reviewer_is_a_different_model_when_one_exists():
    models = [SimpleNamespace(litellm_id=m) for m in ("builder", "other")]
    assert independent_first(models, "builder")[0].litellm_id == "other"
    assert independent_first(models[:1], "builder")[0].litellm_id == "builder"
