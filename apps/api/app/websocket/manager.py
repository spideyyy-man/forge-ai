"""WebSocket connection manager."""
import asyncio
import uuid
from fastapi import WebSocket
from typing import Dict, Optional, Any
import logging
import json
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Manages WebSocket connections for users and devices."""

    def __init__(self):
        self.user_connections: Dict[str, WebSocket] = {}
        self.device_connections: Dict[str, WebSocket] = {}
        # Negotiated per-socket protocol version; 0 is the legacy unversioned contract.
        self.device_protocol_versions: Dict[str, int] = {}
        self.pending_requests: Dict[str, dict] = {}
        # approval_id -> {"future": Future, "user_id": str, "conversation_id": str, "proposal": dict}
        self.pending_approvals: Dict[str, dict] = {}
        # conversation_id -> Event; set when the user asks to stop that run.
        self.cancel_events: Dict[str, "asyncio.Event"] = {}
        # conversation_id -> owner user_id; enforces user authorization on WS cancel.
        self.cancel_owners: Dict[str, str] = {}
        # conversation_id -> owner user_id for currently executing runs.
        self.active_runs: Dict[str, str] = {}

    async def connect_user(self, websocket: WebSocket, user_id: str, *, already_accepted: bool = False):
        """Accept (if needed) and register an authenticated user WebSocket connection."""
        if not already_accepted:
            await websocket.accept()
        previous = self.user_connections.get(user_id)
        if previous is not None and previous is not websocket:
            try:
                await previous.close(code=1000, reason="Superseded by new connection")
            except Exception:
                pass
        self.user_connections[user_id] = websocket
        logger.info(f"User {user_id} connected via WebSocket")

    async def connect_device(self, websocket: WebSocket, device_id: str, *, protocol_version: int = 0):
        """Register a device WebSocket connection and its negotiated protocol version."""
        previous = self.device_connections.get(device_id)
        if previous is not None and previous is not websocket:
            try:
                await previous.close(code=1000, reason="Superseded by new agent connection")
            except Exception:
                pass
        self.device_connections[device_id] = websocket
        self.device_protocol_versions[device_id] = protocol_version
        logger.info("Device %s connected via WebSocket (protocol v%s)", device_id, protocol_version)
        await self._persist_device_presence(device_id, connected=True)

    def disconnect_user(self, user_id: str, websocket: Optional[WebSocket] = None):
        """Remove a user connection and fail-close any approvals they were awaiting."""
        current = self.user_connections.get(user_id)
        if websocket is not None and current is not websocket:
            return
        self.user_connections.pop(user_id, None)
        self._fail_user_approvals(user_id)
        logger.info(f"User {user_id} disconnected")

    def disconnect_device(self, device_id: str, websocket: Optional[WebSocket] = None):
        """Remove a device connection (socket only; see mark_device_disconnected to persist).

        Also fails any in-flight tool-call futures for this device so callers fail fast
        instead of blocking the full request timeout."""
        current = self.device_connections.get(device_id)
        if websocket is not None and current is not websocket:
            return
        self.device_connections.pop(device_id, None)
        self.device_protocol_versions.pop(device_id, None)
        self._fail_device_requests(device_id)
        logger.info(f"Device {device_id} disconnected")

    async def disconnect_and_close_device(
        self,
        device_id: str,
        *,
        code: int = 1008,
        reason: str = "Device revoked",
    ) -> bool:
        """Immediately disconnect and close an active device WebSocket (e.g. on revocation)."""
        ws = self.device_connections.pop(device_id, None)
        self.device_protocol_versions.pop(device_id, None)
        self._fail_device_requests(device_id)
        if ws is None:
            return False
        try:
            await ws.send_json({"type": "auth_error", "message": reason})
        except Exception:
            pass
        try:
            await ws.close(code=code, reason=reason)
        except Exception:
            pass
        logger.info(f"Device {device_id} forcibly closed: {reason}")
        return True

    def _fail_user_approvals(self, user_id: str):
        """Reject (fail-closed) any pending approvals the departing user owned."""
        for approval_id, info in list(self.pending_approvals.items()):
            if info.get("user_id") != user_id:
                continue
            future = info.get("future")
            if future and not future.done():
                future.set_result(False)

    def _fail_device_requests(self, device_id: str):
        """Fail any in-flight tool calls awaiting the departing device."""
        for correlation_id, info in list(self.pending_requests.items()):
            if info.get("device_id") != device_id:
                continue
            future = info.get("future")
            if future and not future.done():
                future.set_exception(ConnectionError(f"Local agent {device_id} disconnected"))

    # --- Active run tracking (per conversation) -------------------------------
    def register_active_run(self, conversation_id: str, user_id: str) -> bool:
        """Mark a conversation run as active. Returns False if that conversation is already running."""
        cid = str(conversation_id)
        if cid in self.active_runs:
            return False
        self.active_runs[cid] = str(user_id)
        return True

    def is_run_active(self, conversation_id: str) -> bool:
        """Return True if a run is currently executing for this conversation."""
        return str(conversation_id) in self.active_runs

    def finish_active_run(self, conversation_id: str):
        """Clear the active run marker for a conversation."""
        self.active_runs.pop(str(conversation_id), None)

    # --- Run cancellation (cooperative, conversation-scoped) ------------------
    def get_cancel_event(self, conversation_id: str, *, user_id: Optional[str] = None) -> "asyncio.Event":
        """Return (creating if needed) the cancel Event for a conversation's run."""
        cid = str(conversation_id)
        event = self.cancel_events.get(cid)
        if event is None:
            event = asyncio.Event()
            self.cancel_events[cid] = event
        if user_id is not None:
            self.cancel_owners[cid] = str(user_id)
        return event

    def request_cancel(self, conversation_id: str, *, user_id: Optional[str] = None) -> bool:
        """Signal a running task to stop. Returns True if a run was registered to cancel.

        When ``user_id`` is provided and the run has a recorded owner, cross-user
        cancellation attempts are rejected. Also fail-closes any pending approval
        belonging solely to this conversation so cancellation unblocks immediately.
        """
        cid = str(conversation_id)
        event = self.cancel_events.get(cid)
        if event is None:
            return False
        owner = self.cancel_owners.get(cid)
        if user_id is not None and owner is not None and owner != str(user_id):
            logger.warning(
                "Rejected cross-user cancel request for conversation %s by user %s",
                cid,
                user_id,
            )
            return False
        event.set()
        self._fail_conversation_approvals(cid)
        return True

    def _fail_conversation_approvals(self, conversation_id: str):
        """Reject (fail-closed) any pending approvals belonging to one conversation."""
        cid = str(conversation_id)
        for approval_id, info in list(self.pending_approvals.items()):
            if info.get("conversation_id") != cid:
                continue
            future = info.get("future")
            if future and not future.done():
                future.set_result(False)

    def is_cancelled(self, conversation_id: str) -> bool:
        event = self.cancel_events.get(str(conversation_id))
        return bool(event and event.is_set())

    def clear_cancel(self, conversation_id: str):
        cid = str(conversation_id)
        self.cancel_events.pop(cid, None)
        self.cancel_owners.pop(cid, None)

    async def mark_device_disconnected(self, device_id: str, websocket: Optional[WebSocket] = None):
        """Remove the socket and persist DISCONNECTED + last_seen in the DB."""
        if websocket is not None and self.device_connections.get(device_id) is not websocket:
            return
        self.disconnect_device(device_id, websocket=websocket)
        try:
            from app.websocket.transport_store import mark_ambiguous_outbound
            await mark_ambiguous_outbound(device_id)
        except Exception:
            logger.exception("Could not mark ambiguous outbound messages for %s", device_id)
        await self._persist_device_presence(device_id, connected=False)

    async def touch_device(self, device_id: str):
        """Record a heartbeat: refresh last_seen_at (and reaffirm ACTIVE)."""
        await self._persist_device_presence(device_id, connected=True)

    async def _persist_device_presence(self, device_id: str, *, connected: bool):
        """Write live presence to the devices table. Best-effort: never raises into the
        WebSocket loop. `status` tracks connectivity; REVOKED is never overridden."""
        # Imported lazily to avoid an import cycle (database/models import late).
        import uuid as _uuid
        from datetime import datetime, timezone
        from sqlalchemy import select
        from app.core.database import AsyncSessionLocal
        from app.models.device import Device, DeviceStatus
        try:
            dev_uuid = _uuid.UUID(str(device_id))
        except (ValueError, TypeError):
            return
        try:
            async with AsyncSessionLocal() as db:
                result = await db.execute(select(Device).where(Device.id == dev_uuid))
                device = result.scalar_one_or_none()
                if device is None:
                    return
                if device.status != DeviceStatus.REVOKED:
                    device.status = DeviceStatus.ACTIVE if connected else DeviceStatus.DISCONNECTED
                device.last_seen_at = datetime.now(timezone.utc)
                await db.commit()
                revoked = device.status == DeviceStatus.REVOKED
            # Revocation may have been handled by another worker, which cannot
            # close a socket this process holds; the next heartbeat does.
            if revoked and connected:
                await self.disconnect_and_close_device(str(dev_uuid))
        except Exception as e:  # pragma: no cover - defensive; presence is non-critical
            logger.warning("Could not persist presence for device %s: %s", device_id, e)

    async def send_to_user(self, user_id: str, message: dict):
        """Send a message to a specific user."""
        ws = self.user_connections.get(user_id)
        if ws:
            try:
                await ws.send_json(message)
            except Exception as e:
                logger.error(f"Error sending to user {user_id}: {e}")
                self.disconnect_user(user_id)

    async def send_to_device(self, device_id: str, message: dict) -> None:
        """Send to a connected device or fail immediately when delivery cannot be attempted."""
        ws = self.device_connections.get(device_id)
        if ws is None:
            raise ConnectionError(f"Local agent {device_id} is not connected")
        protocol_version = self.device_protocol_versions.get(device_id, 0)
        outbound = dict(message)
        if protocol_version == 1:
            outbound.setdefault("protocol_version", 1)
            outbound.setdefault("message_id", str(uuid.uuid4()))
            outbound.setdefault("device_id", device_id)
            outbound.setdefault("occurred_at", datetime.now(timezone.utc).isoformat())
        durable = protocol_version == 1 and outbound.get("type") != "message_ack"
        if durable:
            from app.websocket.transport_store import persist_outbound, record_outbound_attempt
            replay_safe = outbound.get("type") in {
                "execution_assignment",
                "execution_release",
                "cancel_execution",
                "execution_lease_status",
                "ping",
            }
            # Persist before any network write. A failure here must fail closed.
            await persist_outbound(device_id, outbound, replay_safe=replay_safe)
            await record_outbound_attempt(device_id, outbound["message_id"])
        try:
            await ws.send_json(outbound)
        except Exception as exc:
            logger.error("Error sending to device %s: %s", device_id, exc)
            self.disconnect_device(device_id, websocket=ws)
            if durable:
                from app.websocket.transport_store import mark_ambiguous_outbound
                await mark_ambiguous_outbound(device_id)
            raise ConnectionError(f"Failed to send a message to local agent {device_id}") from exc

    async def replay_pending_device_messages(self, device_id: str) -> int:
        """Replay safe messages and never-attempted messages after a v1 reconnect."""
        if self.device_protocol_versions.get(device_id) != 1:
            return 0
        from app.websocket.transport_store import replayable_outbound, record_outbound_attempt
        ws = self.device_connections.get(device_id)
        if ws is None:
            return 0
        messages = await replayable_outbound(device_id)
        sent = 0
        for message in messages:
            if self.device_connections.get(device_id) is not ws:
                break
            await record_outbound_attempt(device_id, message["message_id"])
            try:
                await ws.send_json(message)
                sent += 1
            except Exception:
                logger.exception("Could not replay device message %s", message.get("message_id"))
                self.disconnect_device(device_id, websocket=ws)
                from app.websocket.transport_store import mark_ambiguous_outbound
                await mark_ambiguous_outbound(device_id)
                break
        return sent

    def is_device_connected(self, device_id: str) -> bool:
        """Check if a device is connected."""
        return device_id in self.device_connections

    def get_connected_devices(self) -> list[str]:
        """Get list of connected device IDs."""
        return list(self.device_connections.keys())

    async def broadcast_to_user_devices(self, user_id: str, message: dict):
        """Broadcast a message to all devices of a user."""
        # Broadcast to devices mapped to user if tracked
        pass

    async def request_user_approval(
        self,
        user_id: str,
        conversation_id: str,
        proposal: Dict[str, Any],
        timeout_seconds: int = 300,
    ) -> bool:
        """Send an approval request to the user and await their decision.

        Returns True if approved, False if rejected, the user is not connected, or the
        request times out. Fail-closed: a missing/late decision never silently applies a
        change. The frontend resolves this by sending an ``approval_decision`` message.
        """
        if user_id not in self.user_connections:
            logger.info("Approval requested but user %s not connected; auto-rejecting.", user_id)
            return False

        approval_id = str(uuid.uuid4())
        loop = asyncio.get_running_loop()
        future: asyncio.Future = loop.create_future()
        self.pending_approvals[approval_id] = {
            "future": future,
            "user_id": str(user_id),
            "conversation_id": str(conversation_id),
            "proposal": proposal,
        }

        await self.send_to_user(user_id, {
            "type": "approval_request",
            "approval_id": approval_id,
            "conversation_id": str(conversation_id),
            "proposal": proposal,
        })

        try:
            return bool(await asyncio.wait_for(future, timeout=timeout_seconds))
        except asyncio.TimeoutError:
            logger.info("Approval %s timed out; auto-rejecting.", approval_id)
            return False
        finally:
            self.pending_approvals.pop(approval_id, None)

    def get_pending_approval(
        self,
        conversation_id: str,
        *,
        user_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Return the active pending approval for a conversation (for refresh/tab restore)."""
        cid = str(conversation_id)
        for approval_id, info in list(self.pending_approvals.items()):
            if info.get("conversation_id") != cid:
                continue
            if user_id is not None and info.get("user_id") != str(user_id):
                continue
            future = info.get("future")
            if future is not None and future.done():
                continue
            return {
                "approval_id": approval_id,
                "conversation_id": cid,
                "proposal": info.get("proposal"),
            }
        return None

    def resolve_approval(
        self,
        approval_id: str,
        approved: bool,
        *,
        note: Optional[str] = None,
        user_id: Optional[str] = None,
        conversation_id: Optional[str] = None,
    ) -> bool:
        """Resolve a pending approval future from a user's decision. Returns True if matched."""
        info = self.pending_approvals.get(approval_id)
        if not info:
            return False
        if user_id is not None and info.get("user_id") != str(user_id):
            logger.warning(
                "Rejected cross-user approval decision for %s by user %s",
                approval_id,
                user_id,
            )
            return False
        if conversation_id is not None and info.get("conversation_id") != str(conversation_id):
            logger.warning(
                "Rejected cross-conversation approval decision for %s (expected %s, got %s)",
                approval_id,
                info.get("conversation_id"),
                conversation_id,
            )
            return False
        future = info.get("future")
        # Consume the approval synchronously before resolving the waiter. This makes
        # decisions one-shot: replayed frames (including concurrent duplicates) fail.
        if future is None or future.done():
            return False
        # The loop holds the same proposal dict, so a reason for "no" travels with it.
        if not approved and isinstance(note, str) and note.strip():
            info["proposal"]["user_note"] = note.strip()[:1000]
        future.set_result(bool(approved))
        self.pending_approvals.pop(approval_id, None)
        return True


# Global singleton
connection_manager = ConnectionManager()
