"""Tests for the approval-gated editing primitives (apply_edit / revert_file / git rollback)."""
import pytest
from pathlib import Path

from app.config import AgentConfig
from app.security.path_validator import PathValidator
from app.security.audit import AuditLogger
from app.filesystem.operations import FileSystemOperations, compute_unified_diff
from app.git_ops.operations import GitOperations


def _fs(tmp_path: Path) -> FileSystemOperations:
    validator = PathValidator([str(tmp_path)])
    audit = AuditLogger(log_path=tmp_path / "audit.jsonl")
    return FileSystemOperations(validator, audit, AgentConfig())


def test_compute_unified_diff_counts():
    info = compute_unified_diff("a\nb\nc\n", "a\nB\nc\nd\n", "x.txt")
    assert info["additions"] == 2   # 'B' and 'd'
    assert info["deletions"] == 1   # 'b'
    assert "+B" in info["diff"] and "-b" in info["diff"]


async def test_apply_edit_dry_run_does_not_write(tmp_path: Path):
    fs = _fs(tmp_path)
    target = tmp_path / "mod.py"
    target.write_text("print('old')\n", encoding="utf-8")

    res = await fs.apply_edit(str(target), "print('new')\n", dry_run=True)
    assert res["success"] is True
    assert res["dry_run"] is True
    assert res["additions"] == 1 and res["deletions"] == 1
    assert res["created"] is False
    # File on disk is untouched by a dry run.
    assert target.read_text(encoding="utf-8") == "print('old')\n"


async def test_apply_edit_writes_and_returns_undo_buffer(tmp_path: Path):
    fs = _fs(tmp_path)
    target = tmp_path / "mod.py"
    target.write_text("print('old')\n", encoding="utf-8")

    res = await fs.apply_edit(str(target), "print('new')\n", dry_run=False)
    assert res["success"] is True
    assert res["old_content"] == "print('old')\n"
    assert target.read_text(encoding="utf-8") == "print('new')\n"

    # Revert using the captured undo buffer restores the original bytes.
    rev = await fs.revert_file(str(target), original_content=res["old_content"])
    assert rev["success"] is True and rev["action"] == "restored"
    assert target.read_text(encoding="utf-8") == "print('old')\n"


async def test_apply_edit_new_file_then_revert_deletes(tmp_path: Path):
    fs = _fs(tmp_path)
    target = tmp_path / "pkg" / "new_file.py"

    res = await fs.apply_edit(str(target), "x = 1\n", dry_run=False)
    assert res["success"] is True and res["created"] is True
    assert target.exists()

    rev = await fs.revert_file(str(target), was_created=True)
    assert rev["success"] is True and rev["action"] == "deleted"
    assert not target.exists()


async def test_replace_in_file_preview_apply_and_occurrence_guard(tmp_path: Path):
    fs = _fs(tmp_path)
    target = tmp_path / "mod.py"
    target.write_text("def greet():\n    return 'hello'\n", encoding="utf-8")

    args = {
        "path": str(target),
        "old_text": "    return 'hello'",
        "new_text": "    return 'hi'",
    }
    preview = await fs.replace_in_file(**args, dry_run=True)
    assert preview["success"] is True and preview["dry_run"] is True
    assert preview["additions"] == 1 and preview["deletions"] == 1
    assert target.read_text(encoding="utf-8") == "def greet():\n    return 'hello'\n"

    applied = await fs.replace_in_file(**args)
    assert applied["success"] is True
    assert applied["old_content"] == "def greet():\n    return 'hello'\n"
    assert target.read_text(encoding="utf-8") == "def greet():\n    return 'hi'\n"

    mismatch = await fs.replace_in_file(**args)
    assert mismatch["success"] is False
    assert "found 0" in mismatch["error"]
    assert target.read_text(encoding="utf-8") == "def greet():\n    return 'hi'\n"


async def test_apply_edit_refuses_protected_file(tmp_path: Path):
    fs = _fs(tmp_path)
    env = tmp_path / ".env"
    env.write_text("SECRET=1\n", encoding="utf-8")

    res = await fs.apply_edit(str(env), "SECRET=hacked\n")
    assert res["success"] is False
    assert "protected" in res["error"].lower()
    # Untouched.
    assert env.read_text(encoding="utf-8") == "SECRET=1\n"


async def test_apply_edit_rejects_path_outside_workspace(tmp_path: Path):
    fs = _fs(tmp_path)
    outside = tmp_path.parent / "escape.txt"
    with pytest.raises(PermissionError):
        await fs.apply_edit(str(outside), "nope\n")


async def test_git_checkpoint_and_rollback(tmp_path: Path):
    from git import Repo

    repo = Repo.init(tmp_path)
    with repo.config_writer() as cw:
        cw.set_value("user", "name", "Test")
        cw.set_value("user", "email", "test@example.com")

    tracked = tmp_path / "app.py"
    tracked.write_text("print('v1')\n", encoding="utf-8")
    repo.index.add(["app.py"])
    base = repo.index.commit("initial")

    validator = PathValidator([str(tmp_path)])
    audit = AuditLogger(log_path=tmp_path / "audit.jsonl")
    git_ops = GitOperations(validator, audit)

    # Checkpoint before the agent edits.
    ckpt = await git_ops.create_checkpoint(str(tmp_path), "[FORGE AI] before edit")
    assert ckpt["success"] is True and ckpt["created"] is True

    # Agent changes the file.
    tracked.write_text("print('v2-broken')\n", encoding="utf-8")

    # Roll back to the checkpoint; working tree returns to v1 without altering HEAD.
    rb = await git_ops.rollback(str(tmp_path), ckpt["checkpoint_id"])
    assert rb["success"] is True
    assert tracked.read_text(encoding="utf-8") == "print('v1')\n"
    assert repo.head.commit.hexsha == base.hexsha


async def test_apply_edit_rejects_file_changed_since_preview(tmp_path: Path):
    import hashlib
    fs = _fs(tmp_path)
    target = tmp_path / "mod.py"
    target.write_text("original\n", encoding="utf-8")
    preview = await fs.apply_edit(str(target), "approved\n", dry_run=True)
    assert preview["success"] is True
    assert preview["original_sha256"] == hashlib.sha256(target.read_bytes()).hexdigest()

    target.write_text("concurrent change\n", encoding="utf-8")
    applied = await fs.apply_edit(
        str(target), "approved\n", dry_run=False,
        expected_sha256=preview["original_sha256"], expected_exists=True,
    )
    assert applied["success"] is False
    assert applied["stale_preview"] is True
    assert target.read_text(encoding="utf-8") == "concurrent change\n"


async def test_apply_edit_rejects_file_created_after_preview(tmp_path: Path):
    fs = _fs(tmp_path)
    target = tmp_path / "new.py"
    preview = await fs.apply_edit(str(target), "approved\n", dry_run=True)
    assert preview["expected_exists"] is False
    target.write_text("someone else's file\n", encoding="utf-8")
    applied = await fs.apply_edit(
        str(target), "approved\n", dry_run=False,
        expected_sha256=None, expected_exists=False,
    )
    assert applied["success"] is False and applied["stale_preview"] is True
    assert target.read_text(encoding="utf-8") == "someone else's file\n"


async def test_replace_in_file_rejects_file_changed_since_preview(tmp_path: Path):
    fs = _fs(tmp_path)
    target = tmp_path / "mod.py"
    target.write_text("value = 1\n", encoding="utf-8")
    preview = await fs.replace_in_file(
        str(target), "value = 1", "value = 2", dry_run=True,
    )
    target.write_text("value = 3\n", encoding="utf-8")
    applied = await fs.replace_in_file(
        str(target), "value = 1", "value = 2",
        expected_sha256=preview["original_sha256"],
    )
    assert applied["success"] is False and applied["stale_preview"] is True
    assert target.read_text(encoding="utf-8") == "value = 3\n"


async def test_checkpoint_preview_approve_apply_and_rollback_end_to_end(tmp_path: Path):
    """Exercise the real Git checkpoint + preview + apply + rollback chain."""
    from git import Repo

    repo = Repo.init(tmp_path)
    with repo.config_writer() as config:
        config.set_value("user", "name", "Forge E2E")
        config.set_value("user", "email", "e2e@forge.local")

    target = tmp_path / "app.py"
    target.write_text("value = 'before'\n", encoding="utf-8")
    repo.index.add(["app.py"])
    repo.index.commit("baseline")

    fs = _fs(tmp_path)
    git_ops = GitOperations(
        PathValidator([str(tmp_path)]),
        AuditLogger(log_path=tmp_path / "git-audit.jsonl"),
    )

    checkpoint = await git_ops.create_checkpoint(str(tmp_path), "Forge E2E before write")
    assert checkpoint["success"] is True
    checkpoint_id = checkpoint["checkpoint_id"]

    # Preview is read-only and contains the content fingerprint to which approval binds.
    preview = await fs.apply_edit(str(target), "value = 'approved'\n", dry_run=True)
    assert preview["success"] is True
    assert target.read_text(encoding="utf-8") == "value = 'before'\n"

    # Simulate approval, then apply only against the exact previewed content.
    applied = await fs.apply_edit(
        str(target), "value = 'approved'\n", dry_run=False,
        expected_sha256=preview["original_sha256"],
        expected_exists=preview["expected_exists"],
    )
    assert applied["success"] is True
    assert target.read_text(encoding="utf-8") == "value = 'approved'\n"

    # Real rollback restores the checkpointed workspace state.
    rollback = await git_ops.rollback(str(tmp_path), checkpoint_id)
    assert rollback["success"] is True
    assert target.read_text(encoding="utf-8") == "value = 'before'\n"
