"""Tests for the shared Forge Context Engine composition contract."""
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.agents import context_engine


@pytest.mark.asyncio
async def test_context_engine_composes_project_skills_repository_and_history(monkeypatch, tmp_path):
    from app.core import project_settings
    from app.skills import library, runtime
    from app.agents import context as repo_context
    from app.agents import conversation_compaction

    project_root = tmp_path / "project"
    project_root.mkdir()
    project = SimpleNamespace(
        id=uuid4(),
        name="Payments",
        root_path=str(project_root),
        settings={"instructions": "Use typed APIs."},
    )
    captured = {}

    def fake_project_context(**kwargs):
        captured["project"] = kwargs
        return {
            "workspace_path": str(project_root),
            "project_instructions": "Use typed APIs.",
            "project_memory": "Decision: preserve refund idempotency.",
            "verification_commands": [{"command": "pytest -q", "label": "tests"}],
        }

    async def fake_write(_db, _user_id, skill_ids):
        captured["written"] = skill_ids

    def fake_skills(*args, **kwargs):
        captured["skills"] = kwargs
        return {"instructions": "Use the reviewed API testing skill.", "skill_ids": ["api-testing"]}

    def fake_repo_budget(window, prompt, fixed):
        captured["repo_budget_args"] = (window, prompt, fixed)
        return 1200

    def fake_repo(root, prompt, budget):
        captured["repo_args"] = (root, prompt, budget)
        return "src/refunds.py: def issue_refund(...): ..."

    async def fake_history(db, conversation_id, prompt, **kwargs):
        captured["history"] = (conversation_id, prompt, kwargs)
        return {"context": "RECENT CONVERSATION\nPrior decision: retain idempotency.", "compacted": False}

    monkeypatch.setattr(project_settings, "build_project_task_context", fake_project_context)
    monkeypatch.setattr(library, "write_enabled_skills", fake_write)
    monkeypatch.setattr(runtime, "load_project_skills", fake_skills)
    monkeypatch.setattr(repo_context, "repository_context_budget", fake_repo_budget)
    monkeypatch.setattr(repo_context, "build_repo_context", fake_repo)
    monkeypatch.setattr(conversation_compaction, "resolve_context_window", lambda candidates, model: 64_000)
    monkeypatch.setattr(conversation_compaction, "prepare_conversation_context", fake_history)

    bundle = await context_engine.prepare_agent_context(
        db=object(),
        conversation_id=uuid4(),
        user_id="user-123",
        prompt="Fix refund idempotency",
        project=project,
        workspace_path=str(tmp_path),
        project_memory_extra="Approved shared memory",
        user_settings={
            "skill_preferences": {
                "enabled_skill_ids": ["api-testing"],
                "reviewed": {"blocked-skill": {"decision": "rejected"}},
            }
        },
        requested_work_mode="backend",
        model_candidates=[],
        model_id=None,
        local_only=True,
        configured_keys={},
    )

    assert bundle.workspace_path == str(project_root)
    assert bundle.project_instructions == "Use typed APIs."
    assert "Decision: preserve refund idempotency." in bundle.project_memory
    assert "Approved shared memory" in bundle.project_memory
    assert captured["written"] == ["api-testing"]
    assert bundle.active_skills == ["api-testing"]
    assert bundle.repo_context.startswith("src/refunds.py")
    assert "CURRENT USER REQUEST (AUTHORITATIVE)" in bundle.prompt
    assert bundle.verification_commands == [{"command": "pytest -q", "label": "tests"}]
    assert captured["skills"]["global_enabled_ids"] == ["api-testing"]
    assert captured["skills"]["blocked_skill_ids"] == ["blocked-skill"]
    assert captured["repo_args"][2] == 1200

    manifest = bundle.manifest()
    by_id = {source["source_id"]: source for source in manifest}
    assert by_id["project.instructions"]["scope"] == "project"
    assert by_id["project.memory"]["trust"] == "approved-reference"
    assert by_id["skills.selected"]["trust"] == "untrusted-guidance"
    assert by_id["repository.task_evidence"]["trust"] == "untrusted-reference"
    assert by_id["conversation.summary_and_recent_turns"]["scope"] == "conversation"
    assert all("content" not in source for source in manifest)
    assert bundle.compact_after_response is None


@pytest.mark.asyncio
async def test_context_engine_reports_unavailable_repository_and_history(monkeypatch, tmp_path):
    from app.agents import context as repo_context
    from app.agents import conversation_compaction

    def fail_repo(*args, **kwargs):
        raise OSError("workspace unavailable")

    async def fail_history(*args, **kwargs):
        raise RuntimeError("history store unavailable")

    monkeypatch.setattr(repo_context, "repository_context_budget", lambda *args: 800)
    monkeypatch.setattr(repo_context, "build_repo_context", fail_repo)
    monkeypatch.setattr(conversation_compaction, "resolve_context_window", lambda *args: 32_000)
    monkeypatch.setattr(conversation_compaction, "prepare_conversation_context", fail_history)

    class FakeDB:
        async def rollback(self):
            return None

    bundle = await context_engine.prepare_agent_context(
        db=FakeDB(),
        conversation_id=uuid4(),
        user_id="user-123",
        prompt="Explain the project",
        project=None,
        workspace_path=str(tmp_path),
        model_candidates=[],
        configured_keys={},
    )

    by_id = {source.source_id: source for source in bundle.sources}
    assert by_id["repository.task_evidence"].status == "unavailable"
    assert by_id["conversation.summary_and_recent_turns"].status == "unavailable"
    assert bundle.prompt == "Explain the project"
