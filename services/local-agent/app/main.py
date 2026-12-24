"""FORGE AI Local Workspace Agent — Main entry point."""
import asyncio
import signal
import logging
import os
import uuid
from pathlib import Path
from typing import Optional

from app.config import AgentConfig
from app.connection.websocket_client import WebSocketClient
from app.tools.registry import ToolRegistry
from app.filesystem.operations import FileSystemOperations
from app.terminal.executor import CommandExecutor
from app.terminal.session import SessionManager
from app.terminal.process_manager import ProcessManager
from app.git_ops.operations import GitOperations
from app.search.text_search import TextSearch
from app.search.file_search import FileSearch
from app.testing.runner import TestRunner
from app.diagnostics.collector import DiagnosticCollector
from app.indexing.discovery import ProjectDiscovery
from app.indexing.indexer import CodebaseIndexer
from app.security.path_validator import PathValidator
from app.security.command_policy import CommandPolicy
from app.security.audit import AuditLogger
from app.logging_config.setup import setup_logging

logger = logging.getLogger(__name__)


class ForgeAgent:
    """Main FORGE AI Local Workspace Agent."""

    def __init__(self, config_path: str = "forge-agent.toml", server_url: Optional[str] = None, debug: bool = False):
        self.config_path = Path(config_path).expanduser().resolve()
        self.config = AgentConfig.load(self.config_path)
        if server_url:
            self.config.server_url = server_url
        if debug:
            self.config.log_level = "DEBUG"

        setup_logging(self.config.log_level)

        # Initialize security
        # Configured patterns extend the built-in ones; they never remove them.
        self.path_validator = PathValidator(
            self.config.approved_workspaces,
            list(dict.fromkeys(PathValidator().protected_patterns + self.config.protected_patterns)),
        )
        self.command_policy = CommandPolicy()
        self.audit_logger = AuditLogger()

        # Initialize operations
        self.fs_ops = FileSystemOperations(self.path_validator, self.audit_logger, self.config)
        self.cmd_executor = CommandExecutor(
            self.command_policy,
            self.audit_logger,
            self.config,
            path_validator=self.path_validator,
        )
        self.session_manager = SessionManager(self.config)
        self.process_manager = ProcessManager()
        self.git_ops = GitOperations(self.path_validator, self.audit_logger)
        self.text_search = TextSearch(self.path_validator)
        self.file_search = FileSearch(self.path_validator)
        self.test_runner = TestRunner(self.cmd_executor)
        self.diagnostics = DiagnosticCollector(self.config)
        self.indexer = CodebaseIndexer()

        # Initialize tool registry
        self.tool_registry = ToolRegistry()
        self._register_tools()

        # Resolve device credentials: explicit config wins, otherwise fall back to
        # the encrypted token store written during pairing (`run.py --pair`).
        self.device_id = self.config.device_id
        self.auth_token = self.config.auth_token
        if not self.auth_token:
            try:
                from app.authentication import token_store
                stored = token_store.load_token()
                if stored and stored.get("auth_token"):
                    self.device_id = stored.get("device_id", self.device_id)
                    self.auth_token = stored["auth_token"]
            except Exception as exc:
                logger.warning(f"Could not read stored credentials: {exc}")

        # WebSocket client
        transport_root = (
            Path(os.environ["LOCALAPPDATA"]) / "ForgeAI"
            if os.environ.get("LOCALAPPDATA")
            else Path.home() / ".forge-ai"
        )
        self.ws_client = WebSocketClient(
            server_url=self.config.server_url,
            device_id=self.device_id,
            auth_token=self.auth_token,
            on_message=self._handle_message,
            heartbeat_interval=self.config.heartbeat_interval,
            max_reconnect_delay=self.config.max_reconnect_delay,
            inbox_path=transport_root / "transport.sqlite3",
        )

        self._shutdown_event = asyncio.Event()
        self._inflight_tasks: set[asyncio.Task] = set()
        self._active_execution_leases: dict[str, dict] = {}
        self._lease_heartbeat_tasks: dict[str, asyncio.Task] = {}

    def _register_tools(self):
        """Register all available tools."""
        # Filesystem tools
        self.tool_registry.register("list_directory", self.fs_ops.list_directory)
        self.tool_registry.register("read_file", self.fs_ops.read_file)
        self.tool_registry.register("write_file", self.fs_ops.write_file)
        self.tool_registry.register("apply_edit", self.fs_ops.apply_edit)
        self.tool_registry.register("replace_in_file", self.fs_ops.replace_in_file)
        self.tool_registry.register("revert_file", self.fs_ops.revert_file)
        self.tool_registry.register("create_file", self.fs_ops.create_file)
        self.tool_registry.register("create_directory", self.fs_ops.create_directory)
        self.tool_registry.register("rename_file", self.fs_ops.rename_file)
        self.tool_registry.register("move_file", self.fs_ops.move_file)
        self.tool_registry.register("delete_file", self.fs_ops.delete_file)
        self.tool_registry.register("get_file_metadata", self.fs_ops.get_file_metadata)

        # Terminal tools
        self.tool_registry.register("execute_command", self.cmd_executor.execute)
        self.tool_registry.register("list_processes", self.process_manager.list_processes)

        # Git tools
        self.tool_registry.register("git_status", self.git_ops.status)
        self.tool_registry.register("git_diff", self.git_ops.diff)
        self.tool_registry.register("git_log", self.git_ops.log)
        self.tool_registry.register("git_branch", self.git_ops.branch)
        self.tool_registry.register("git_checkout", self.git_ops.checkout)
        self.tool_registry.register("git_commit", self.git_ops.commit)
        self.tool_registry.register("git_init", self.git_ops.init)
        self.tool_registry.register("git_create_checkpoint", self.git_ops.create_checkpoint)
        self.tool_registry.register("git_list_checkpoints", self.git_ops.list_checkpoints)
        self.tool_registry.register("git_rollback", self.git_ops.rollback)

        # Search tools
        self.tool_registry.register("search_text", self.text_search.search)
        self.tool_registry.register("search_files", self.file_search.search)

        # Testing tools
        self.tool_registry.register("discover_tests", self.test_runner.discover)
        self.tool_registry.register("run_tests", self.test_runner.run_tests)
        self.tool_registry.register("run_linter", self.test_runner.run_linter)
        self.tool_registry.register("run_build", self.test_runner.run_build)
        self.tool_registry.register("collect_diagnostics", self.diagnostics.collect)

        # Code Intelligence & Indexing tools
        self.tool_registry.register("inspect_project_architecture", lambda root_path: ProjectDiscovery.inspect_repository(
            str(self.path_validator.resolve_and_validate(root_path))))
        self.tool_registry.register("index_workspace", lambda root_path, force=False: self.indexer.index_workspace(
            str(self.path_validator.resolve_and_validate(root_path)), force_reindex=force))
        self.tool_registry.register("search_symbols", lambda query, limit=50: self.indexer.search_symbols(query, limit))
        self.tool_registry.register("index_stats", lambda: self.indexer.index_stats())

    async def _handle_message(self, message: dict):
        """Handle incoming WebSocket messages without blocking cancel/control frames."""
        msg_type = message.get("type", "unknown")

        if msg_type == "message_ack":
            return None
        elif msg_type == "tool_request":
            task = asyncio.create_task(self._handle_tool_request(message))
            self._inflight_tasks.add(task)
            task.add_done_callback(self._inflight_tasks.discard)
            return task
        elif msg_type == "workspace_approval_request":
            return await self._handle_workspace_approval_request(message)
        elif msg_type == "execution_assignment":
            return await self._handle_execution_assignment(message)
        elif msg_type == "execution_lease_status":
            await self._handle_execution_lease_status(message)
        elif msg_type == "execution_release":
            await self._stop_execution_lease(str(message.get("execution_id") or ""))
        elif msg_type == "cancel_execution":
            execution_id = str(message.get("execution_id") or "")
            cancelled = await self.cmd_executor.cancel(execution_id) if execution_id else False
            logger.info("Cancel execution request for %s (cancelled=%s)", execution_id, cancelled)
            return await self.ws_client.send({
                "type": "cancel_ack",
                "execution_id": execution_id,
                "cancelled": cancelled,
            })
        elif msg_type == "ping":
            return await self.ws_client.send({"type": "pong", "correlation_id": message.get("id")})
        else:
            logger.warning(f"Unknown message type: {msg_type}")

    async def _handle_execution_assignment(self, message: dict):
        """Accept a versioned, leased execution assignment without executing untrusted payloads."""
        execution_id = message.get("execution_id")
        lease_token = message.get("lease_token")
        message_id = message.get("message_id")
        assignment_message_id = message.get("assignment_message_id")
        lease_seconds = message.get("lease_seconds", 90)
        if (
            type(message.get("protocol_version")) is not int
            or message.get("protocol_version") != 1
            or not isinstance(execution_id, str)
            or not isinstance(lease_token, str)
            or len(lease_token) < 32
            or len(lease_token) > 128
            or not isinstance(message_id, str)
            or not message_id
            or len(message_id) > 64
            or not isinstance(assignment_message_id, str)
            or not assignment_message_id
            or len(assignment_message_id) > 64
        ):
            await self.ws_client.send({
                "type": "execution_protocol_error",
                "protocol_version": 1,
                "message_id": str(uuid.uuid4()),
                "reason": "invalid_assignment_envelope",
            })
            return

        try:
            uuid.UUID(execution_id)
        except (TypeError, ValueError):
            await self.ws_client.send({
                "type": "execution_protocol_error",
                "protocol_version": 1,
                "message_id": str(uuid.uuid4()),
                "reason": "invalid_execution_id",
            })
            return
        try:
            lease_seconds = max(30, min(int(lease_seconds), 300))
        except (TypeError, ValueError):
            lease_seconds = 90

        await self._stop_execution_lease(execution_id)
        self._active_execution_leases[execution_id] = {
            "lease_token": lease_token,
            "lease_seconds": lease_seconds,
            "assignment_message_id": assignment_message_id,
        }
        accepted = await self.ws_client.send({
            "type": "execution_accepted",
            "protocol_version": 1,
            "message_id": str(uuid.uuid4()),
            "execution_id": execution_id,
            "assignment_message_id": assignment_message_id,
            "lease_token": lease_token,
        })
        if accepted is False:
            await self._stop_execution_lease(execution_id)
            return False
        task = asyncio.create_task(self._execution_lease_heartbeat_loop(execution_id))
        self._lease_heartbeat_tasks[execution_id] = task
        return True

    async def _execution_lease_heartbeat_loop(self, execution_id: str):
        """Renew accepted assignments independently of tool execution and UI traffic."""
        try:
            while execution_id in self._active_execution_leases:
                await asyncio.sleep(20)
                lease = self._active_execution_leases.get(execution_id)
                if lease is None:
                    return
                await self.ws_client.send({
                    "type": "execution_lease_heartbeat",
                    "protocol_version": 1,
                    "message_id": str(uuid.uuid4()),
                    "execution_id": execution_id,
                    "lease_token": lease["lease_token"],
                    "lease_seconds": lease["lease_seconds"],
                })
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Execution lease heartbeat failed for %s: %s", execution_id, exc)

    async def _handle_execution_lease_status(self, message: dict):
        """Stop renewing a lease when the server rejects or revokes it."""
        if type(message.get("protocol_version")) is not int or message.get("protocol_version") != 1:
            return
        execution_id = str(message.get("execution_id") or "")
        if not execution_id:
            return
        if message.get("active") is False:
            await self._stop_execution_lease(execution_id)

    async def _stop_execution_lease(self, execution_id: str):
        if not execution_id:
            return
        self._active_execution_leases.pop(execution_id, None)
        task = self._lease_heartbeat_tasks.pop(execution_id, None)
        if task and task is not asyncio.current_task() and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def _handle_workspace_approval_request(self, message: dict):
        """Manage one exact approved root through the authenticated device channel."""
        request_id = str(message.get("correlation_id") or "")
        action = str(message.get("action") or "")
        path = message.get("path")
        response = {
            "type": "workspace_approval_response",
            "correlation_id": request_id,
            "action": action,
            "success": False,
        }
        try:
            if action == "list":
                response["approved_workspaces"] = list(self.config.approved_workspaces)
            elif action == "inspect":
                resolved, covered = self.config.resolve_workspace_approval(path or "")
                response.update({
                    "path": str(resolved),
                    "already_approved": covered,
                    "approved_workspaces": list(self.config.approved_workspaces),
                })
            elif action == "approve":
                resolved, changed = self.config.add_approved_workspace(path or "")
                self.path_validator.approved_workspaces = self.config.approved_workspaces
                if changed:
                    self.config.save_to_toml(self.config_path)
                response.update({
                    "path": resolved,
                    "changed": changed,
                    "approved_workspaces": list(self.config.approved_workspaces),
                })
            elif action == "revoke":
                removed = self.config.remove_approved_workspace(path or "")
                if not removed:
                    raise ValueError("That exact folder is not currently an approved root.")
                self.path_validator.approved_workspaces = self.config.approved_workspaces
                self.config.save_to_toml(self.config_path)
                response.update({
                    "path": str(path),
                    "changed": True,
                    "approved_workspaces": list(self.config.approved_workspaces),
                })
            else:
                raise ValueError("Unsupported workspace approval action.")
            response["success"] = True
        except (OSError, RuntimeError, ValueError, TypeError) as exc:
            response["error"] = str(exc)
            response["approved_workspaces"] = list(self.config.approved_workspaces)

        return await self.ws_client.send(response)

    async def _handle_tool_request(self, message: dict):
        """Execute a tool and send the response."""
        tool_name = message.get("tool_name", "")
        arguments = message.get("arguments", {})
        correlation_id = message.get("id", "")

        import time
        start = time.time()

        try:
            result = await self.tool_registry.execute(tool_name, arguments)
            elapsed = (time.time() - start) * 1000

            return await self.ws_client.send({
                "type": "tool_response",
                "correlation_id": correlation_id,
                "success": True,
                "result": result,
                "execution_time_ms": elapsed,
            })
        except Exception as e:
            elapsed = (time.time() - start) * 1000
            logger.error(f"Tool execution error ({tool_name}): {e}")

            return await self.ws_client.send({
                "type": "tool_response",
                "correlation_id": correlation_id,
                "success": False,
                "error": str(e),
                "execution_time_ms": elapsed,
            })

    async def run(self):
        """Run the agent."""
        logger.info("FORGE AI Local Agent starting...")
        logger.info(f"Server: {self.config.server_url}")
        logger.info(f"Approved workspaces: {self.config.approved_workspaces}")

        if not self.auth_token:
            logger.error(
                "This agent is not paired yet. Open FORGE AI in your browser, click "
                "'Connect Agent' to get a pairing code and device ID, then run:\n"
                "    python run.py --pair <CODE> --device-id <DEVICE_ID>"
            )
            return

        # Setup signal handlers
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, lambda: self._shutdown_event.set())
            except NotImplementedError:
                # Windows doesn't support add_signal_handler for all signals
                pass

        try:
            # Start WebSocket connection
            ws_task = asyncio.create_task(self.ws_client.connect())
            shutdown_task = asyncio.create_task(self._shutdown_event.wait())

            done, pending = await asyncio.wait(
                [ws_task, shutdown_task],
                return_when=asyncio.FIRST_COMPLETED,
            )

            for task in pending:
                task.cancel()

        except KeyboardInterrupt:
            pass
        finally:
            logger.info("FORGE AI Local Agent shutting down...")
            for execution_id in list(self._active_execution_leases):
                await self._stop_execution_lease(execution_id)
            await self.ws_client.disconnect()
            await self.cmd_executor.cancel_all()
            await self.session_manager.cleanup()
            self.process_manager.cleanup()
            logger.info("Shutdown complete.")
