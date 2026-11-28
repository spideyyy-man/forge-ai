"""Security tests for canonical path validation and filesystem tool boundaries."""

import os
from pathlib import Path
import pytest

from app.config import AgentConfig
from app.filesystem.operations import FileSystemOperations
from app.security.audit import AuditLogger
from app.security.path_validator import (
    PathValidator,
    check_traversal,
    validate_path,
)


def _make_fs(root: Path) -> tuple[PathValidator, FileSystemOperations]:
    validator = PathValidator([str(root)])
    audit = AuditLogger(log_path=root / "audit.jsonl")
    return validator, FileSystemOperations(validator, audit, AgentConfig())


def _try_symlink(link: Path, target: Path, target_is_directory: bool = False) -> bool:
    try:
        os.symlink(target, link, target_is_directory=target_is_directory)
        return True
    except OSError:
        return False


# --- Traversal & Windows path syntax checks ---

@pytest.mark.parametrize(
    "bad_path",
    [
        "",
        "   ",
        "foo\x00bar.txt",
        "../outside.txt",
        "sub/../../outside.txt",
        r"sub\..\..\outside.txt",
        r"\\server\share\secret.txt",
        "//server/share/secret.txt",
        r"\\?\C:\Windows\System32\cmd.exe",
        r"\\.\pipe\docker_engine",
        "notes.txt:hidden_stream",
        "notes.txt::$DATA",
        r"C:\workspace\notes.txt:zone.identifier",
        r"C:\workspace\CON",
        r"C:\workspace\NUL.txt",
        r"C:\workspace\sub\COM1",
    ],
)
def test_check_traversal_rejects_unsafe_patterns(bad_path: str):
    assert check_traversal(bad_path) is True


def test_validate_path_allows_in_root_and_nonexistent_nested(tmp_path: Path):
    ws = tmp_path / "workspace"
    ws.mkdir()
    nested = ws / "src" / "new_pkg" / "module.py"
    assert validate_path(nested, [ws], allow_nonexistent=True) is True
    assert validate_path(nested, [ws], allow_nonexistent=False) is False


def test_validate_path_rejects_out_of_root_and_traversal(tmp_path: Path):
    ws = tmp_path / "workspace"
    ws.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")

    assert validate_path(outside, [ws]) is False
    assert validate_path(str(ws / ".." / "outside.txt"), [ws]) is False
    assert validate_path(str(ws / "sub" / ".." / ".." / "outside.txt"), [ws]) is False


def test_validate_path_rejects_protected_files(tmp_path: Path):
    ws = tmp_path / "workspace"
    ws.mkdir()
    validator = PathValidator([str(ws)])

    for name in (".env", ".env.local", ".ENV", "server.pem", "private.key", "id_rsa", "sub/.env.prod"):
        target = ws / name
        assert validator.is_valid(target) is False
        assert validator.is_protected(target) is True


def test_symlink_escapes_file_and_parent_directory(tmp_path: Path):
    ws = tmp_path / "workspace"
    ws.mkdir()
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    outside_file = outside_dir / "secret.txt"
    outside_file.write_text("top-secret", encoding="utf-8")

    file_link = ws / "linked_file.txt"
    dir_link = ws / "linked_dir"
    if not _try_symlink(file_link, outside_file, target_is_directory=False):
        pytest.skip("OS does not permit unprivileged symlink creation in this environment")
    if not _try_symlink(dir_link, outside_dir, target_is_directory=True):
        pytest.skip("OS does not permit unprivileged directory symlink creation in this environment")

    validator = PathValidator([str(ws)])

    # Direct file symlink outside root -> denied
    assert validator.is_valid(file_link) is False
    # Existing file inside parent-directory symlink -> denied
    assert validator.is_valid(dir_link / "secret.txt") is False
    # Nonexistent file inside parent-directory symlink -> denied
    assert validator.is_valid(dir_link / "new_subdir" / "payload.txt", allow_nonexistent=True) is False

    # Symlink inside root pointing to protected .env inside root -> denied
    env_file = ws / ".env"
    env_file.write_text("SECRET=1", encoding="utf-8")
    benign_link = ws / "readme_alias.txt"
    if _try_symlink(benign_link, env_file, target_is_directory=False):
        assert validator.is_valid(benign_link) is False


def test_parent_directory_symlink_escape_logic_without_os_privilege(tmp_path: Path, monkeypatch):
    """Verify parent-directory and file symlink escape rejection even when OS lacks symlink privilege."""
    ws = tmp_path / "workspace"
    ws.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    fake_link_dir = ws / "linked_dir"
    fake_link_dir.mkdir()

    orig_is_symlink = Path.is_symlink
    orig_resolve = Path.resolve

    def _fake_is_symlink(self: Path) -> bool:
        if os.path.normcase(str(self)) == os.path.normcase(str(fake_link_dir)):
            return True
        return orig_is_symlink(self)

    def _fake_resolve(self: Path, strict: bool = False) -> Path:
        if os.path.normcase(str(self)) == os.path.normcase(str(fake_link_dir)):
            return outside.resolve(strict=False)
        return orig_resolve(self, strict=strict)

    monkeypatch.setattr(Path, "is_symlink", _fake_is_symlink)
    monkeypatch.setattr(Path, "resolve", _fake_resolve)

    validator = PathValidator([str(ws)])
    # Direct symlink dir -> denied
    assert validator.is_valid(fake_link_dir) is False
    # Nonexistent nested target beneath symlinked parent dir -> denied
    assert validator.is_valid(fake_link_dir / "nested" / "new_file.txt", allow_nonexistent=True) is False


# --- End-to-end allow/deny tests across filesystem tool methods ---

@pytest.mark.asyncio
async def test_filesystem_tools_allow_in_workspace_and_deny_escapes_and_protected(tmp_path: Path):
    ws = tmp_path / "workspace"
    ws.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    env_file = ws / ".env"
    env_file.write_text("API_KEY=secret", encoding="utf-8")

    _, fs = _make_fs(ws)

    # Allowed: create -> read -> write -> move -> delete inside workspace
    f1 = ws / "hello.txt"
    f2 = ws / "renamed.txt"
    assert (await fs.create_file(str(f1), "v1"))["success"] is True
    assert (await fs.read_file(str(f1)))["content"] == "v1"
    assert (await fs.write_file(str(f1), "v2"))["success"] is True
    assert (await fs.move_file(str(f1), str(f2)))["success"] is True
    assert f2.read_text(encoding="utf-8") == "v2"
    assert (await fs.delete_file(str(f2)))["success"] is True
    assert not f2.exists()

    # Denied (out-of-root): read, write, create, move, delete
    for coro in (
        fs.read_file(str(outside)),
        fs.write_file(str(outside), "pwn"),
        fs.create_file(str(tmp_path / "new_out.txt"), "pwn"),
        fs.move_file(str(outside), str(ws / "stolen.txt")),
        fs.delete_file(str(outside)),
    ):
        with pytest.raises(PermissionError):
            await coro

    # Denied (protected .env): read, write, create, move, delete
    assert (await fs.read_file(str(env_file)))["success"] is False
    assert (await fs.write_file(str(env_file), "overwrite"))["success"] is False
    assert (await fs.create_file(str(ws / ".env.local"), "new"))["success"] is False
    assert (await fs.move_file(str(env_file), str(ws / "public.txt")))["success"] is False
    assert (await fs.delete_file(str(env_file)))["success"] is False
    assert env_file.read_text(encoding="utf-8") == "API_KEY=secret"
