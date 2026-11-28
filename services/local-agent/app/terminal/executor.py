"""Command execution with security policy, bounded output, and process-tree cleanup.

Security note:
    Commands execute via the platform shell (``asyncio.create_subprocess_shell``)
    to preserve standard Windows developer workflows (pipes, scripts, tooling).
    ``CommandPolicy`` is defense-in-depth, NOT an OS sandbox; stronger isolation
    (containers/Job Objects/restricted tokens) is outside Phase 1 scope.
"""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import psutil

from app.security.audit import AuditLogger
from app.security.command_policy import CommandPolicy
from app.security.path_validator import PathValidator

logger = logging.getLogger(__name__)

DEFAULT_MAX_OUTPUT_BYTES = 1024 * 1024  # 1 MiB per stream
_CHUNK_SIZE = 8192

# Environment variable name fragments stripped from inherited subprocess environments
# so agent/host credentials do not silently leak into child commands.
_SENSITIVE_ENV_FRAGMENTS = (
    "SECRET",
    "TOKEN",
    "PASSWORD",
    "PASSWD",
    "API_KEY",
    "APIKEY",
    "PRIVATE_KEY",
    "CREDENTIAL",
    "AUTH_KEY",
    "DATABASE_URL",
    "ENCRYPTION_KEY",
    "OPENAI_KEY",
    "ANTHROPIC_KEY",
    "GEMINI_KEY",
)


def build_safe_env(extra_env: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Build a sanitized environment dictionary for child command execution."""
    sanitized: Dict[str, str] = {}
    for key, value in os.environ.items():
        upper = key.upper()
        if any(frag in upper for frag in _SENSITIVE_ENV_FRAGMENTS):
            continue
        sanitized[key] = value

    if extra_env:
        for key, value in extra_env.items():
            if isinstance(key, str) and value is not None:
                sanitized[key] = str(value)

    return sanitized


async def _read_stream_bounded(
    stream: Optional[asyncio.StreamReader],
    max_bytes: int,
) -> Tuple[bytes, bool]:
    """Read an async stream up to ``max_bytes``, draining any excess to prevent deadlock."""
    if stream is None:
        return b"", False

    buf = bytearray()
    truncated = False
    while True:
        chunk = await stream.read(_CHUNK_SIZE)
        if not chunk:
            break
        remaining = max_bytes - len(buf)
        if remaining > 0:
            if len(chunk) <= remaining:
                buf.extend(chunk)
            else:
                buf.extend(chunk[:remaining])
                truncated = True
        else:
            truncated = True
    return bytes(buf), truncated


def _kill_process_tree(process: asyncio.subprocess.Process) -> None:
    """Best-effort termination of a subprocess and all of its descendants."""
    pid = process.pid
    if pid is None:
        return

    try:
        parent = psutil.Process(pid)
        children = parent.children(recursive=True)
        for child in children:
            try:
                child.terminate()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        try:
            parent.terminate()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

        _, alive = psutil.wait_procs([*children, parent], timeout=1.5)
        for proc in alive:
            try:
                proc.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
    except psutil.NoSuchProcess:
        pass
    except Exception as exc:
        logger.warning("psutil tree kill fallback for pid %s: %s", pid, exc)
        try:
            process.kill()
        except ProcessLookupError:
            pass


class CommandExecutor:
    """Execute commands with security policy, cwd validation, bounded output, and cleanup."""

    def __init__(
        self,
        policy: CommandPolicy,
        audit: AuditLogger,
        config,
        path_validator: Optional[PathValidator] = None,
    ):
        self.policy = policy
        self.audit = audit
        self.path_validator = path_validator
        self.timeout = getattr(config, "terminal_timeout", 300)
        self.max_output_bytes = getattr(config, "max_output_bytes", DEFAULT_MAX_OUTPUT_BYTES)
        self._active_processes: Dict[str, asyncio.subprocess.Process] = {}
        self._cancelled_ids: set[str] = set()

    async def cancel(self, execution_id: str) -> bool:
        """Terminate an in-flight command execution and its process tree by execution_id."""
        process = self._active_processes.get(execution_id)
        if process is None:
            return False
        self._cancelled_ids.add(execution_id)
        _kill_process_tree(process)
        return True

    async def cancel_all(self) -> int:
        """Terminate all in-flight command executions (e.g. on agent shutdown)."""
        count = 0
        for process in list(self._active_processes.values()):
            _kill_process_tree(process)
            count += 1
        self._active_processes.clear()
        return count

    async def execute(
        self,
        command: str,
        cwd: Optional[str] = None,
        timeout: Optional[float] = None,
        env: Optional[Dict[str, str]] = None,
        execution_id: Optional[str] = None,
        max_output_bytes: Optional[int] = None,
        **kwargs,
    ) -> Dict[str, Any]:
        """Execute a command and return bounded stdout/stderr and execution metadata."""
        effective_timeout = timeout if timeout is not None else self.timeout
        effective_max_bytes = max_output_bytes if max_output_bytes is not None else self.max_output_bytes
        exec_id = execution_id or str(uuid.uuid4())

        # Check command policy
        risk = self.policy.classify(command)
        allowed = self.policy.is_allowed(command)
        if not allowed:
            self.audit.log("execute_command", command, False, {"reason": "blocked", "risk": risk.value})
            return {
                "success": False,
                "error": f"Command blocked by security policy (risk: {risk.value})",
                "command": command,
                "risk_level": risk.value,
            }

        # Validate working directory if provided
        validated_cwd: Optional[str] = None
        if cwd is not None:
            if self.path_validator is not None:
                try:
                    cwd_path = self.path_validator.resolve_and_validate(cwd, allow_nonexistent=False)
                except PermissionError as exc:
                    self.audit.log("execute_command", command, False, {"reason": "invalid_cwd", "cwd": cwd})
                    return {
                        "success": False,
                        "error": f"Working directory rejected: {exc}",
                        "command": command,
                    }
            else:
                cwd_path = Path(cwd).expanduser().resolve(strict=False)

            if not cwd_path.exists() or not cwd_path.is_dir():
                self.audit.log("execute_command", command, False, {"reason": "cwd_not_directory", "cwd": cwd})
                return {
                    "success": False,
                    "error": f"Working directory does not exist or is not a directory: {cwd}",
                    "command": command,
                }
            validated_cwd = str(cwd_path)

        self.audit.log("execute_command", command, True, {"risk": risk.value, "cwd": validated_cwd})

        safe_env = build_safe_env(env)
        spawn_kwargs: Dict[str, Any] = {
            "stdout": asyncio.subprocess.PIPE,
            "stderr": asyncio.subprocess.PIPE,
            "cwd": validated_cwd,
            "env": safe_env,
        }
        if sys.platform == "win32":
            spawn_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP

        start = time.time()
        process: Optional[asyncio.subprocess.Process] = None
        try:
            process = await asyncio.create_subprocess_shell(command, **spawn_kwargs)
            self._active_processes[exec_id] = process

            stdout_task = asyncio.create_task(_read_stream_bounded(process.stdout, effective_max_bytes))
            stderr_task = asyncio.create_task(_read_stream_bounded(process.stderr, effective_max_bytes))

            try:
                await asyncio.wait_for(process.wait(), timeout=effective_timeout)
                (stdout_bytes, stdout_trunc), (stderr_bytes, stderr_trunc) = await asyncio.gather(
                    stdout_task, stderr_task
                )
            except asyncio.TimeoutError:
                _kill_process_tree(process)
                try:
                    await asyncio.wait_for(process.wait(), timeout=3.0)
                except asyncio.TimeoutError:
                    pass
                for task in (stdout_task, stderr_task):
                    task.cancel()
                await asyncio.gather(stdout_task, stderr_task, return_exceptions=True)
                elapsed = (time.time() - start) * 1000
                return {
                    "success": False,
                    "error": f"Command timed out after {effective_timeout}s",
                    "timed_out": True,
                    "command": command,
                    "duration_ms": elapsed,
                }
            except asyncio.CancelledError:
                _kill_process_tree(process)
                for task in (stdout_task, stderr_task):
                    task.cancel()
                await asyncio.gather(stdout_task, stderr_task, return_exceptions=True)
                raise

            elapsed = (time.time() - start) * 1000
            was_cancelled = exec_id in self._cancelled_ids
            if was_cancelled:
                return {
                    "success": False,
                    "cancelled": True,
                    "error": "Command cancelled by user",
                    "command": command,
                    "exit_code": process.returncode,
                    "stdout": stdout_bytes.decode("utf-8", errors="replace"),
                    "stderr": stderr_bytes.decode("utf-8", errors="replace"),
                    "truncated": stdout_trunc or stderr_trunc,
                    "duration_ms": elapsed,
                }
            return {
                "success": process.returncode == 0,
                "command": command,
                "exit_code": process.returncode,
                "stdout": stdout_bytes.decode("utf-8", errors="replace"),
                "stderr": stderr_bytes.decode("utf-8", errors="replace"),
                "truncated": stdout_trunc or stderr_trunc,
                "duration_ms": elapsed,
            }

        except asyncio.CancelledError:
            raise
        except Exception as e:
            if process is not None and process.returncode is None:
                _kill_process_tree(process)
            elapsed = (time.time() - start) * 1000
            return {
                "success": False,
                "error": str(e),
                "command": command,
                "duration_ms": elapsed,
            }
        finally:
            self._active_processes.pop(exec_id, None)
            self._cancelled_ids.discard(exec_id)
