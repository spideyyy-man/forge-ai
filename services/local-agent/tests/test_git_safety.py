"""Git safety tests verifying checkpoints and rollback preserve all pre-existing user work."""

from pathlib import Path
import pytest
from git import Repo

from app.git_ops.operations import GitOperations
from app.security.audit import AuditLogger
from app.security.path_validator import PathValidator


def _init_throwaway_repo(tmp_path: Path) -> tuple[Repo, GitOperations, str]:
    repo = Repo.init(tmp_path)
    with repo.config_writer() as cw:
        cw.set_value("user", "name", "Forge Test")
        cw.set_value("user", "email", "test@forge.local")

    (tmp_path / "base.py").write_text("base = 1\n", encoding="utf-8")
    (tmp_path / "staged.txt").write_text("original staged\n", encoding="utf-8")
    (tmp_path / "unstaged.txt").write_text("original unstaged\n", encoding="utf-8")
    repo.index.add(["base.py", "staged.txt", "unstaged.txt"])
    base_commit = repo.index.commit("initial commit")

    validator = PathValidator([str(tmp_path)])
    audit = AuditLogger(log_path=tmp_path / "audit.jsonl")
    return repo, GitOperations(validator, audit), base_commit.hexsha


@pytest.mark.asyncio
async def test_checkpoint_and_rollback_preserve_staged_unstaged_and_untracked_work(tmp_path: Path):
    repo, git_ops, base_sha = _init_throwaway_repo(tmp_path)

    # Create pre-existing user work across all three states:
    # 1. Staged modification
    (tmp_path / "staged.txt").write_text("user staged edit\n", encoding="utf-8")
    repo.index.add(["staged.txt"])
    # 2. Unstaged modification
    (tmp_path / "unstaged.txt").write_text("user unstaged edit\n", encoding="utf-8")
    # 3. Untracked user file
    (tmp_path / "user_notes.txt").write_text("important user notes\n", encoding="utf-8")

    # Create FORGE checkpoint BEFORE agent touches anything.
    ckpt = await git_ops.create_checkpoint(str(tmp_path), "[FORGE AI] before agent run")
    assert ckpt["success"] is True
    assert ckpt["created"] is True

    # Verify checkpoint itself did NOT alter HEAD or collapse staged/unstaged/untracked state.
    assert repo.head.commit.hexsha == base_sha
    assert "staged.txt" in [d.a_path for d in repo.index.diff("HEAD")]
    assert "unstaged.txt" in [d.a_path for d in repo.index.diff(None)]
    assert "user_notes.txt" in repo.untracked_files

    # Simulate destructive/messy agent changes:
    (tmp_path / "base.py").write_text("base = 999 # agent broke this\n", encoding="utf-8")
    (tmp_path / "staged.txt").write_text("agent overwrote staged\n", encoding="utf-8")
    (tmp_path / "unstaged.txt").write_text("agent overwrote unstaged\n", encoding="utf-8")
    (tmp_path / "user_notes.txt").unlink()
    (tmp_path / "agent_created.py").write_text("print('junk')\n", encoding="utf-8")
    (tmp_path / "agent_dir").mkdir()
    (tmp_path / "agent_dir" / "extra.py").write_text("x = 1\n", encoding="utf-8")

    # Roll back to the FORGE checkpoint.
    rb = await git_ops.rollback(str(tmp_path), ckpt["checkpoint_id"])
    assert rb["success"] is True
    assert "agent_created.py" in rb["removed_files"]
    assert "agent_dir/extra.py" in rb["removed_files"]

    # Verify ALL pre-existing user work is preserved in its EXACT original Git state:
    assert repo.head.commit.hexsha == base_sha
    assert (tmp_path / "base.py").read_text(encoding="utf-8") == "base = 1\n"
    assert (tmp_path / "staged.txt").read_text(encoding="utf-8") == "user staged edit\n"
    assert (tmp_path / "unstaged.txt").read_text(encoding="utf-8") == "user unstaged edit\n"
    assert (tmp_path / "user_notes.txt").read_text(encoding="utf-8") == "important user notes\n"

    # Staged stays staged, unstaged stays unstaged, untracked stays untracked!
    staged_paths = [d.a_path for d in repo.index.diff("HEAD")]
    unstaged_paths = [d.a_path for d in repo.index.diff(None)]
    assert "staged.txt" in staged_paths
    assert "unstaged.txt" in unstaged_paths
    assert "unstaged.txt" not in staged_paths
    assert "user_notes.txt" in repo.untracked_files

    # Agent-created files and empty directories were cleaned up.
    assert not (tmp_path / "agent_created.py").exists()
    assert not (tmp_path / "agent_dir").exists()


@pytest.mark.asyncio
async def test_rollback_to_raw_ref_refuses_to_destroy_dirty_user_work(tmp_path: Path):
    repo, git_ops, base_sha = _init_throwaway_repo(tmp_path)

    (tmp_path / "unstaged.txt").write_text("user unsaved work\n", encoding="utf-8")
    (tmp_path / "user_notes.txt").write_text("untracked user file\n", encoding="utf-8")

    rb = await git_ops.rollback(str(tmp_path), base_sha)
    assert rb["success"] is False
    assert "uncommitted" in rb["error"].lower() or "untracked" in rb["error"].lower()
    # User work is completely untouched!
    assert (tmp_path / "unstaged.txt").read_text(encoding="utf-8") == "user unsaved work\n"
    assert (tmp_path / "user_notes.txt").read_text(encoding="utf-8") == "untracked user file\n"


@pytest.mark.asyncio
async def test_rollback_removes_only_new_symlink_or_junction_and_preserves_target_dir(tmp_path: Path):
    """Regression test for P1: rollback must unlink only a post-checkpoint symlink/junction
    pointing to an existing in-repo directory, preserving the target directory and its files."""
    import os
    import subprocess
    import sys

    repo, git_ops, _ = _init_throwaway_repo(tmp_path)

    # Commit an existing directory with important contents inside the repository.
    important_dir = tmp_path / "important_dir"
    important_dir.mkdir()
    keep_file = important_dir / "keep.txt"
    keep_file.write_text("do not delete me\n", encoding="utf-8")
    repo.index.add(["important_dir/keep.txt"])
    repo.index.commit("add important_dir")

    # Create checkpoint BEFORE the new link is introduced.
    ckpt = await git_ops.create_checkpoint(str(tmp_path), "[FORGE AI] before link")
    assert ckpt["success"] is True

    # Create a new directory symlink (or Windows directory junction if unprivileged) pointing to important_dir.
    new_link = tmp_path / "added_link_to_important"
    link_created = False
    try:
        os.symlink(important_dir, new_link, target_is_directory=True)
        link_created = True
    except OSError:
        if sys.platform == "win32":
            proc = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(new_link), str(important_dir)],
                capture_output=True,
                text=True,
            )
            link_created = proc.returncode == 0
    if not link_created:
        pytest.skip("OS does not allow creating symlinks or directory junctions in this environment")

    assert os.path.lexists(new_link)

    # Roll back to the pre-link checkpoint.
    rb = await git_ops.rollback(str(tmp_path), ckpt["checkpoint_id"])
    assert rb["success"] is True

    # Only the new link is removed; the existing target directory and its contents MUST survive.
    assert not os.path.lexists(new_link)
    assert important_dir.exists() and important_dir.is_dir()
    assert keep_file.exists()
    assert keep_file.read_text(encoding="utf-8") == "do not delete me\n"


@pytest.mark.asyncio
async def test_a_new_folder_can_be_snapshotted_without_any_git_identity(tmp_path: Path, monkeypatch):
    empty = tmp_path / "no-config"
    empty.write_text("[user]\n\tuseConfigOnly = true\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    project = tmp_path / "new-app"
    project.mkdir()
    ops = GitOperations(PathValidator([str(project)]), AuditLogger(log_path=tmp_path / "audit.jsonl"))

    assert not (await ops.create_checkpoint(str(project)))["success"]
    assert (await ops.init(str(project)))["created"] is True
    assert (await ops.init(str(project)))["created"] is False
    checkpoint = await ops.create_checkpoint(str(project))
    assert checkpoint["success"], checkpoint
    (project / "index.html").write_text("hi", encoding="utf-8")
    assert (await ops.rollback(str(project), checkpoint["checkpoint_id"]))["success"]
    assert not (project / "index.html").exists()


@pytest.mark.asyncio
async def test_undo_never_deletes_another_project_nested_inside(tmp_path: Path):
    _, ops, _ = _init_throwaway_repo(tmp_path)
    before = await ops.create_checkpoint(str(tmp_path))
    inner = tmp_path / "inner-app"
    inner.mkdir()
    assert (await ops.init(str(inner)))["success"]
    (inner / "work.py").write_text("mine = 1\n", encoding="utf-8")
    with_inner = await ops.create_checkpoint(str(tmp_path))
    assert with_inner["success"], with_inner

    for checkpoint in (with_inner, before):
        assert (await ops.rollback(str(tmp_path), checkpoint["checkpoint_id"]))["success"]
        assert (inner / "work.py").read_text(encoding="utf-8") == "mine = 1\n"
        assert (inner / ".git").exists()


@pytest.mark.asyncio
async def test_init_refuses_a_folder_another_repository_tracks(tmp_path: Path):
    repo, ops, _ = _init_throwaway_repo(tmp_path)
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "a.py").write_text("a = 1\n", encoding="utf-8")
    repo.index.add(["pkg/a.py"])
    result = await ops.init(str(tmp_path / "pkg"))
    assert not result["success"] and "already belongs" in result["error"]
    assert not (tmp_path / "pkg" / ".git").exists()


@pytest.mark.asyncio
async def test_slow_git_call_keeps_the_agent_responsive():
    import asyncio
    import time
    from app.tools.registry import ToolRegistry

    running, overlapped = [], []

    async def slow(**_):
        overlapped.append(bool(running))
        running.append(1)
        time.sleep(0.4)
        running.pop()
        return {"success": True}

    registry = ToolRegistry()
    registry.register("git_rollback", slow)
    calls = asyncio.gather(registry.execute("git_rollback", {}), registry.execute("git_rollback", {}))
    beats = 0
    while not calls.done():
        await asyncio.sleep(0.02)
        beats += 1
    assert beats >= 5  # the heartbeat kept running
    assert overlapped == [False, False]
    assert (await calls)[0] == {"success": True}
