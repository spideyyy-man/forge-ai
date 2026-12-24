"""WebSocket message handlers."""
import logging
import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import select

from app.websocket.manager import connection_manager

logger = logging.getLogger(__name__)


async def _authenticated_device_owner(device_id: str) -> Optional[str]:
    """Resolve the user bound to an authenticated device; never trust payload user_id."""
    from app.core.database import AsyncSessionLocal
    from app.models.device import Device
    try:
        device_uuid = uuid.UUID(str(device_id))
    except (ValueError, TypeError):
        return None
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Device.user_id).where(Device.id == device_uuid))
        owner = result.scalar_one_or_none()
        return str(owner) if owner is not None else None


async def handle_websocket_message(
    data: dict,
    user_id: Optional[str] = None,
    device_id: Optional[str] = None,
):
    """Route incoming WebSocket messages to appropriate handlers."""
    msg_type = data.get("type", "unknown")

    if device_id:
        await handle_device_message(data, device_id)
    elif user_id:
        await handle_user_message(data, user_id)
    else:
        logger.warning(f"Unroutable WebSocket message: {msg_type}")


async def handle_device_message(data: dict, device_id: str):
    """Validate, deduplicate, dispatch, and acknowledge v1 device messages."""
    protocol_version = connection_manager.device_protocol_versions.get(device_id, 0)
    if protocol_version != 1:
        await _dispatch_device_message(data, device_id)
        return

    if (
        type(data.get("protocol_version")) is not int
        or data.get("protocol_version") != 1
        or data.get("device_id") != device_id
        or not isinstance(data.get("message_id"), str)
        or not data.get("message_id")
        or len(data.get("message_id")) > 64
    ):
        logger.warning("Rejected malformed or mismatched v1 message from device %s", device_id)
        return

    occurred_at = data.get("occurred_at")
    if not isinstance(occurred_at, str) or len(occurred_at) > 40:
        logger.warning("Rejected invalid v1 occurrence timestamp from device %s", device_id)
        return
    try:
        parsed_timestamp = datetime.fromisoformat(occurred_at.replace("Z", "+00:00"))
        if parsed_timestamp.tzinfo is None:
            raise ValueError("timestamp must include a timezone")
    except ValueError:
        logger.warning("Rejected invalid v1 occurrence timestamp from device %s", device_id)
        return

    # ACK frames use the same authenticated envelope but never enter the inbox.
    if data.get("type") == "message_ack":
        from app.websocket.transport_store import acknowledge_outbound
        acknowledged_id = data.get("acknowledged_message_id")
        status = data.get("status")
        if isinstance(acknowledged_id, str) and len(acknowledged_id) <= 64:
            await acknowledge_outbound(device_id, acknowledged_id, status)
        return

    # Heartbeats are intentionally ephemeral; they still trigger pending safe replay.
    if data.get("type") == "heartbeat":
        await _dispatch_device_message(data, device_id)
        await connection_manager.send_to_device(device_id, {
            "type": "message_ack",
            "acknowledged_message_id": data["message_id"],
            "status": "processed",
        })
        await connection_manager.replay_pending_device_messages(device_id)
        return

    from app.websocket.transport_store import claim_inbound, complete_inbound
    claim = await claim_inbound(device_id, data)
    message_id = data["message_id"]
    if claim == "processed":
        await connection_manager.send_to_device(device_id, {
            "type": "message_ack",
            "acknowledged_message_id": message_id,
            "status": "duplicate",
        })
        await connection_manager.replay_pending_device_messages(device_id)
        return
    if claim != "new":
        logger.warning("Device message %s from %s is %s; refusing automatic re-execution", message_id, device_id, claim)
        await connection_manager.send_to_device(device_id, {
            "type": "message_ack",
            "acknowledged_message_id": message_id,
            "status": "uncertain",
        })
        return

    try:
        await _dispatch_device_message(data, device_id)
        await complete_inbound(device_id, message_id)
    except Exception:
        logger.exception("Device message %s from %s failed; receipt remains PROCESSING", message_id, device_id)
        await connection_manager.send_to_device(device_id, {
            "type": "message_ack",
            "acknowledged_message_id": message_id,
            "status": "uncertain",
        })
        return

    await connection_manager.send_to_device(device_id, {
        "type": "message_ack",
        "acknowledged_message_id": message_id,
        "status": "processed",
    })
    await connection_manager.replay_pending_device_messages(device_id)


async def _dispatch_device_message(data: dict, device_id: str):
    """Dispatch one already-authenticated device message."""
    msg_type = data.get("type")
    if msg_type == "heartbeat":
        logger.debug(f"Heartbeat from device {device_id}")
        await connection_manager.touch_device(device_id)

    elif msg_type == "workspace_approval_response":
        correlation_id = data.get("correlation_id")
        request_info = (
            connection_manager.pending_requests.get(correlation_id)
            if isinstance(correlation_id, str) and correlation_id
            else None
        )
        if (
            request_info
            and request_info.get("device_id") == device_id
            and request_info.get("request_type") == "workspace_approval"
        ):
            future = request_info.get("future")
            if future and not future.done():
                future.set_result(data)
        else:
            logger.info("Ignoring unmatched workspace approval response from device %s", device_id)

    elif msg_type == "tool_response":
        correlation_id = data.get("correlation_id")
        if correlation_id and correlation_id in connection_manager.pending_requests:
            request_info = connection_manager.pending_requests.get(correlation_id)
            if request_info and request_info.get("device_id") == device_id:
                # If an async future is waiting for this response, resolve it
                future = request_info.get("future")
                if future and not future.done():
                    future.set_result(data.get("result") if data.get("success", True) else {"error": data.get("error")})

                # Also forward to user if connected
                user_id = request_info.get("user_id")
                if user_id:
                    await connection_manager.send_to_user(user_id, {
                        "type": "tool_result",
                        "correlation_id": correlation_id,
                        "result": data.get("result"),
                        "success": data.get("success", True),
                        "error": data.get("error"),
                    })

    elif msg_type == "execution_stream":
        # The authenticated device record, not the untrusted payload, determines recipient.
        user_id = await _authenticated_device_owner(device_id)
        if user_id:
            await connection_manager.send_to_user(user_id, {
                "type": "execution_stream",
                "content": data.get("content"),
                "stream_type": data.get("stream_type", "stdout"),
            })

    elif msg_type in {"execution_accepted", "execution_lease_heartbeat"}:
        await _handle_execution_lease_message(data, device_id, msg_type)

    elif msg_type == "file_changed":
        logger.debug(f"File changed on device {device_id}: {data.get('path')}")

    else:
        logger.warning(f"Unknown device message type: {msg_type}")


async def _handle_execution_lease_message(data: dict, device_id: str, msg_type: str) -> None:
    """Validate versioned runtime lease messages against the authenticated device."""
    from datetime import datetime, timezone
    from uuid import UUID
    from app.agents.execution_leases import accept_execution_lease, renew_execution_lease
    from app.core.database import AsyncSessionLocal

    if type(data.get("protocol_version")) is not int or data.get("protocol_version") != 1:
        await connection_manager.send_to_device(device_id, {
            "type": "execution_lease_status",
            "protocol_version": 1,
            "execution_id": data.get("execution_id"),
            "active": False,
            "reason": "unsupported_protocol_version",
        })
        return

    execution_id = data.get("execution_id")
    lease_token = data.get("lease_token")
    message_id = data.get("message_id")
    if (
        not isinstance(execution_id, str)
        or not isinstance(lease_token, str)
        or not lease_token
        or len(lease_token) > 128
        or not isinstance(message_id, str)
        or not message_id
        or len(message_id) > 64
    ):
        logger.warning("Rejected malformed execution lease message from device %s", device_id)
        return

    try:
        execution_uuid = UUID(execution_id)
        device_uuid = UUID(device_id)
    except (ValueError, TypeError):
        return

    async with AsyncSessionLocal() as db:
        if msg_type == "execution_accepted":
            active = await accept_execution_lease(
                db,
                execution_id=execution_uuid,
                device_id=device_uuid,
                lease_token=lease_token,
            )
            expires_at = None
        else:
            try:
                lease_seconds = int(data.get("lease_seconds", 90))
            except (TypeError, ValueError):
                lease_seconds = 90
            expires_at = await renew_execution_lease(
                db,
                execution_id=execution_uuid,
                device_id=device_uuid,
                lease_token=lease_token,
                lease_seconds=lease_seconds,
            )
            active = expires_at is not None

    await connection_manager.send_to_device(device_id, {
        "type": "execution_lease_status",
        "protocol_version": 1,
        "message_id": message_id,
        "execution_id": execution_id,
        "active": active,
        "lease_expires_at": expires_at.isoformat() if expires_at else None,
        "server_time": datetime.now(timezone.utc).isoformat(),
        "reason": None if active else "lease_expired_or_revoked",
    })


async def handle_user_message(data: dict, user_id: str):
    """Handle messages from frontend clients."""
    msg_type = data.get("type")

    if msg_type == "ping":
        await connection_manager.send_to_user(user_id, {"type": "pong"})

    elif msg_type == "subscribe":
        logger.info(f"User {user_id} subscribing to: {data.get('channel')}")

    elif msg_type == "approval_decision":
        approval_id = data.get("approval_id")
        approved = bool(data.get("approved"))
        conversation_id = data.get("conversation_id")
        matched = connection_manager.resolve_approval(
            approval_id,
            approved,
            note=data.get("note"),
            user_id=user_id,
            conversation_id=str(conversation_id) if conversation_id else None,
        )
        if not matched:
            logger.info(f"Approval decision for unknown/expired id {approval_id} from user {user_id}")

    elif msg_type == "cancel":
        conversation_id = data.get("conversation_id")
        if conversation_id:
            matched = connection_manager.request_cancel(str(conversation_id), user_id=user_id)
            logger.info(f"Cancel requested by {user_id} for {conversation_id} (matched={matched})")

    else:
        logger.warning(f"Unknown user message type: {msg_type}")
