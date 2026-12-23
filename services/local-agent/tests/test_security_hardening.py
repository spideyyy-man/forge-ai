"""Security regressions for the local agent: search, git, containment and write guards."""
import asyncio
import os
from pathlib import Path
from types import SimpleNamespace

import shutil

import pytest

from app.filesystem.operations import FileSystemOperations
from app.git_ops.operations import GitOperations
from app.security.audit import AuditLogger
from app.security.command_policy import CommandRisk, classify_command
from app.security.path_validator import PathValidator
from app.search.text_search import TextSearch

SECRET = "TOPSECRETVALUE"


@pytest.fixture
def env(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "app.py").write_text("hello = 1\n")
    validator = PathValidator([str(ws)])
    audit = AuditLogger(tmp_path / "audit.jsonl")
    return SimpleNamespace(
        tmp=tmp_path, ws=ws, validator=validator,
        fs=FileSystemOperations(validator, audit, SimpleNamespace(max_file_size_mb=1)),
        git=GitOperations(validator, audit), search=TextSearch(validator),
    )


@pytest.mark.asyncio
async def test_search_query_cannot_inject_ripgrep_flags(env, monkeypatch):
    # An agent started from a console has no piped stdin, so rg walks the cwd.
    real_exec = asyncio.create_subprocess_exec

    async def _exec(*cmd, **kw):
        kw.setdefault("stdin", asyncio.subprocess.DEVNULL)
        return await real_exec(*cmd, **kw)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", _exec)
    marker = env.tmp / "pwned.txt"
    if os.name == "nt":
        script = env.tmp / "pre.cmd"
        script.write_text(f'@echo off\r\necho x> "{marker}"\r\n')
    else:
        script = env.tmp / "pre.sh"
        script.write_text(f'#!/bin/sh\necho x > "{marker}"\n')
        script.chmod(0o755)
    cwd = os.getcwd()
    os.chdir(env.ws)
    try:
        await env.search.search(env.ws.as_posix(), f"--pre={script}")
    finally:
        os.chdir(cwd)
    assert not marker.exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("engine", ["_rg_search", "_python_search", "search"])
async def test_search_never_returns_protected_file_contents(env, engine):
    if engine == "_rg_search" and not shutil.which("rg"):
        pytest.skip("ripgrep is not installed")
    (env.ws / ".env").write_text(f"KEY={SECRET}\n")
    (env.ws / "server.pem").write_text(f"{SECRET}\n")
    patterns = [".env", "*.pem"]
    res = await getattr(env.search, engine)(str(env.ws), SECRET, patterns, 100) \
        if engine != "search" else await env.search.search(str(env.ws), SECRET, patterns)
    assert res["results"] == []


def _repo(env):
    from git import Repo
    repo = Repo.init(env.ws)
    repo.git.config("user.email", "t@example.com")
    repo.git.config("user.name", "t")
    repo.git.add("app.py")
    repo.git.commit("-m", "init")
    return repo


@pytest.mark.asyncio
async def test_git_diff_cannot_write_outside_workspace(env):
    _repo(env)
    (env.ws / "app.py").write_text("hello = 2\n")
    outside = env.tmp / "evil.txt"
    res = await env.git.diff(str(env.ws), file=f"--output={outside}")
    assert not outside.exists() and res["success"] is False


@pytest.mark.asyncio
async def test_git_diff_and_commit_exclude_protected_files(env):
    repo = _repo(env)
    (env.ws / ".env").write_text("A=1\n")
    repo.git.add("-f", ".env")
    repo.git.commit("-m", "tracked env")
    (env.ws / ".env").write_text(f"A={SECRET}\n")
    (env.ws / "key.pem").write_text(SECRET)
    (env.ws / "app.py").write_text("hello = 2\n")

    res = await env.git.diff(str(env.ws))
    assert "hello = 2" in res["diff"] and SECRET not in res["diff"]
    assert (await env.git.diff(str(env.ws), file=".env"))["success"] is False

    assert (await env.git.commit(str(env.ws), "c"))["success"]
    assert repo.git.show("--name-only", "--format=", "HEAD").split() == ["app.py"]


@pytest.mark.asyncio
async def test_git_checkout_rejects_option_like_branch(env):
    _repo(env)
    (env.ws / "app.py").write_text("dirty\n")
    res = await env.git.checkout(str(env.ws), "-f")
    assert res["success"] is False and (env.ws / "app.py").read_text() == "dirty\n"


@pytest.mark.asyncio
async def test_writes_into_git_directory_are_refused(env):
    (env.ws / ".git" / "hooks").mkdir(parents=True)
    for call in (
        env.fs.write_file(str(env.ws / ".git" / "hooks" / "pre-commit"), "x"),
        env.fs.apply_edit(str(env.ws / ".git" / "config"), "x"),
        env.fs.create_file(str(env.ws / ".GIT" / "hooks" / "post-checkout"), "x"),
        env.fs.delete_file(str(env.ws / ".git")),
    ):
        with pytest.raises(PermissionError):
            await call
    assert (env.ws / ".git").is_dir()


@pytest.mark.asyncio
async def test_workspace_root_cannot_be_deleted_or_renamed(env):
    with pytest.raises(PermissionError):
        await env.fs.delete_file(str(env.ws))
    with pytest.raises(PermissionError):
        await env.fs.rename_file(str(env.ws), str(env.ws / "moved"))
    assert (env.ws / "app.py").exists()


@pytest.mark.parametrize("command", ["echo a & npm install x", "dir & some-tool --wipe"])
def test_single_ampersand_chain_is_not_safe(command):
    assert classify_command(command) != CommandRisk.SAFE


def _agent(tmp_path, monkeypatch, extra=""):
    from app.main import ForgeAgent

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    ws = tmp_path / "approved"
    ws.mkdir()
    cfg = tmp_path / "forge-agent.toml"
    cfg.write_text(
        "[agent]\nauth_token = 'test-token'\n" + extra
        + f"[workspaces]\napproved = ['{ws.as_posix()}']\n"
    )
    return ForgeAgent(str(cfg)), ws


@pytest.mark.asyncio
@pytest.mark.parametrize("tool,key", [
    ("index_workspace", "root_path"),
    ("inspect_project_architecture", "root_path"),
    ("discover_tests", "project_path"),
])
async def test_scanning_tools_stay_inside_approved_workspaces(tmp_path, monkeypatch, tool, key):
    agent, ws = _agent(tmp_path, monkeypatch)
    outside = tmp_path / "outside"
    outside.mkdir()
    with pytest.raises(PermissionError):
        await agent.tool_registry.execute(tool, {key: str(outside)})


@pytest.mark.asyncio
async def test_configured_protected_patterns_are_enforced(tmp_path, monkeypatch):
    agent, ws = _agent(tmp_path, monkeypatch, extra="[security]\nprotected_patterns = ['*.vault']\n")
    (ws / "a.vault").write_text("x")
    (ws / ".env").write_text("x")
    for name in ("a.vault", ".env"):
        assert (await agent.tool_registry.execute("read_file", {"path": str(ws / name)}))["success"] is False


def test_home_ancestors_cannot_be_approved():
    from app.config import AgentConfig

    with pytest.raises(ValueError):
        AgentConfig().resolve_workspace_approval(Path.home().parent)


def test_audit_log_redacts_command_secrets(tmp_path):
    import logging
    logging.getLogger("forge.audit").handlers.clear()
    path = tmp_path / "a.jsonl"
    AuditLogger(path).log("execute_command", "deploy --token=abcdefghijklmnop123456", True)
    logging.getLogger("forge.audit").handlers.clear()
    assert "abcdefghijklmnop123456" not in path.read_text()
