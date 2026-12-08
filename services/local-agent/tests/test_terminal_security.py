"""Security and lifecycle tests for command policy and bounded CommandExecutor."""

import asyncio
import os
import sys
from pathlib import Path
import psutil
import pytest

from app.config import AgentConfig
from app.security.audit import AuditLogger
from app.security.command_policy import CommandPolicy, CommandRisk, classify_command
from app.security.path_validator import PathValidator
from app.terminal.executor import CommandExecutor, build_safe_env


def test_command_policy_prevents_chaining_and_redirection_downgrades():
    assert classify_command("echo hello") == CommandRisk.SAFE
    assert classify_command("pytest -q") == CommandRisk.SAFE
    # Chained commands must take highest segment risk, never SAFE from leading echo
    assert classify_command("echo hello && curl https://example.com") == CommandRisk.MEDIUM
    assert classify_command("echo hello && rm -rf /") == CommandRisk.HIGH
    assert classify_command("echo hello; sudo whoami") == CommandRisk.CRITICAL
    # Redirection / command substitution floored at MEDIUM
    assert classify_command("echo SECRET=1 > .env") == CommandRisk.MEDIUM
    assert classify_command("echo $(whoami)") == CommandRisk.MEDIUM


def test_allowlist_cannot_override_critical_command_safety_floor():
    policy = CommandPolicy(max_allowed_risk=CommandRisk.CRITICAL, allowlist=[".*"])
    allowed, reason = policy.is_allowed("sudo whoami")
    assert allowed is False
    assert "safety floor" in reason.lower()


def test_build_safe_env_strips_sensitive_vars(monkeypatch):
    monkeypatch.setenv("FORGE_AUTH_TOKEN", "super-secret-token")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret")
    monkeypatch.setenv("MY_APP_SECRET", "top-secret")
    monkeypatch.setenv("SAFE_BUILD_FLAG", "1")

    env = build_safe_env({"EXPLICIT_VAR": "ok"})
    assert "FORGE_AUTH_TOKEN" not in env
    assert "OPENAI_API_KEY" not in env
    assert "MY_APP_SECRET" not in env
    assert env.get("SAFE_BUILD_FLAG") == "1"
    assert env.get("EXPLICIT_VAR") == "ok"


@pytest.mark.asyncio
async def test_executor_validates_cwd_against_path_validator(tmp_path: Path):
    ws = tmp_path / "workspace"
    ws.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()

    validator = PathValidator([str(ws)])
    executor = CommandExecutor(
        CommandPolicy(max_allowed_risk=CommandRisk.MEDIUM),
        AuditLogger(log_path=ws / "audit.jsonl"),
        AgentConfig(),
        path_validator=validator,
    )

    ok = await executor.execute("echo ok", cwd=str(ws))
    assert ok["success"] is True

    denied = await executor.execute("echo nope", cwd=str(outside))
    assert denied["success"] is False
    assert "working directory rejected" in denied["error"].lower()


@pytest.mark.asyncio
async def test_executor_bounds_stdout_without_deadlock(tmp_path: Path):
    executor = CommandExecutor(
        CommandPolicy(max_allowed_risk=CommandRisk.MEDIUM),
        AuditLogger(log_path=tmp_path / "audit.jsonl"),
        AgentConfig(),
    )
    py = sys.executable
    cmd = f'"{py}" -c "print(\'A\' * 50000)"'
    res = await executor.execute(cmd, max_output_bytes=2048, timeout=15)
    assert res["success"] is True
    assert res["truncated"] is True
    assert len(res["stdout"]) <= 2048


@pytest.mark.asyncio
async def test_executor_timeout_kills_process_tree(tmp_path: Path):
    pid_file = tmp_path / "child_pid.txt"
    executor = CommandExecutor(
        CommandPolicy(max_allowed_risk=CommandRisk.MEDIUM),
        AuditLogger(log_path=tmp_path / "audit.jsonl"),
        AgentConfig(),
    )
    py = sys.executable
    # Spawn a grandchild python process that writes its PID and sleeps 30s.
    script = (
        "import subprocess, sys, time, pathlib; "
        f"p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)']); "
        f"pathlib.Path(r'{pid_file}').write_text(str(p.pid), encoding='utf-8'); "
        "time.sleep(30)"
    )
    res = await executor.execute(f'"{py}" -c "{script}"', timeout=1.5)
    assert res["success"] is False
    assert res.get("timed_out") is True

    # If the grandchild had time to start, confirm it was terminated by tree cleanup.
    if pid_file.exists():
        child_pid = int(pid_file.read_text(encoding="utf-8").strip())
        await asyncio.sleep(0.2)
        assert not psutil.pid_exists(child_pid), f"Grandchild process {child_pid} leaked after timeout"


@pytest.mark.asyncio
async def test_executor_cancellation_cleans_up_process(tmp_path: Path):
    executor = CommandExecutor(
        CommandPolicy(max_allowed_risk=CommandRisk.MEDIUM),
        AuditLogger(log_path=tmp_path / "audit.jsonl"),
        AgentConfig(),
    )
    py = sys.executable
    task = asyncio.create_task(
        executor.execute(f'"{py}" -c "import time; time.sleep(30)"', timeout=30, execution_id="cancel-me")
    )
    await asyncio.sleep(0.3)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert "cancel-me" not in executor._active_processes


@pytest.mark.asyncio
async def test_executor_cancel_by_execution_id_kills_process_tree_and_marks_cancelled(tmp_path: Path):
    pid_file = tmp_path / "cancel_child_pid.txt"
    executor = CommandExecutor(
        CommandPolicy(max_allowed_risk=CommandRisk.MEDIUM),
        AuditLogger(log_path=tmp_path / "audit.jsonl"),
        AgentConfig(),
    )
    py = sys.executable
    script = (
        "import subprocess, sys, time, pathlib; "
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)']); "
        f"pathlib.Path(r'{pid_file}').write_text(str(p.pid), encoding='utf-8'); "
        "time.sleep(30)"
    )
    task = asyncio.create_task(
        executor.execute(f'"{py}" -c "{script}"', timeout=30, execution_id="exec-cancel-tree")
    )
    # Wait briefly until the subprocess is registered and child starts.
    for _ in range(30):
        if "exec-cancel-tree" in executor._active_processes and pid_file.exists():
            break
        await asyncio.sleep(0.1)

    cancelled = await executor.cancel("exec-cancel-tree")
    assert cancelled is True

    res = await task
    assert res["success"] is False
    assert res.get("cancelled") is True
    assert "exec-cancel-tree" not in executor._active_processes

    if pid_file.exists():
        child_pid = int(pid_file.read_text(encoding="utf-8").strip())
        await asyncio.sleep(0.2)
        assert not psutil.pid_exists(child_pid), f"Grandchild {child_pid} leaked after cancel()"
