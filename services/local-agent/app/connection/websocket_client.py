"""WebSocket client with auto-reconnect and heartbeat."""
import asyncio
import json
import logging
import uuid
from typing import Optional, Callable, Awaitable
from datetime import datetime, timezone
from pathlib import Path

from app.connection.transport_store import DeviceInboxStore

try:
    import websockets
    from websockets.client import connect as ws_connect
except ImportError:
    websockets = None
    ws_connect = None

logger = logging.getLogger(__name__)


class WebSocketClient:
    """WebSocket client for connecting to the FORGE AI cloud backend."""

    def __init__(
        self,
        server_url: str,
        device_id: str,
        auth_token: str,
        on_message: Callable[[dict], Awaitable[None]],
        heartbeat_interval: int = 30,
        max_reconnect_delay: int = 60,
        inbox_path: str | Path | None = None,
    ):
        self.server_url = server_url
        self.device_id = device_id
        self.auth_token = auth_token
        self.on_message = on_message
        self.heartbeat_interval = heartbeat_interval
        self.max_reconnect_delay = max_reconnect_delay

        self._ws = None
        self._connected = False
        self._reconnect_delay = 1
        self._should_run = True
        self._protocol_version = 0
        self._deferred_tasks: set[asyncio.Task] = set()
        self._inbox = DeviceInboxStore(
            inbox_path or (Path.home() / ".forge-ai" / "transport-inbox.sqlite3"),
            encryption_secret=auth_token,
        )

    @property
    def is_connected(self) -> bool:
        return self._connected

    async def connect(self):
        """Connect to the server with auto-reconnect."""
        if not ws_connect:
            logger.error("websockets package is not available.")
            return

        while self._should_run:
            try:
                logger.info(f"Connecting to {self.server_url}...")
                async with ws_connect(self.server_url) as ws:
                    self._ws = ws

                    # Send authentication before marking connected
                    await ws.send(json.dumps({
                        "type": "auth",
                        "device_id": self.device_id,
                        "auth_token": self.auth_token,
                        "protocol_versions": [1],
                    }))

                    # Wait for explicit auth_success within timeout
                    raw_resp = await asyncio.wait_for(ws.recv(), timeout=10.0)
                    response = json.loads(raw_resp)
                    if response.get("type") == "auth_error":
                        logger.error(f"Authentication failed: {response.get('message')}")
                        self._should_run = False
                        return
                    if response.get("type") != "auth_success":
                        logger.error(f"Unexpected authentication response: {response.get('type')}")
                        raise ConnectionError("Unexpected authentication response from server")
                    negotiated_version = response.get("protocol_version", 0)
                    if type(negotiated_version) is not int or negotiated_version not in (0, 1):
                        raise ConnectionError("Server selected an unsupported device protocol version")
                    self._protocol_version = negotiated_version

                    self._connected = True
                    self._reconnect_delay = 1
                    logger.info("Connected and authenticated.")
                    if self._protocol_version == 1:
                        await self._replay_outbound()
                        await self.send({
                            "type": "heartbeat",
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                        })

                    # Start heartbeat and message loop
                    heartbeat_task = asyncio.create_task(self._heartbeat_loop())
                    try:
                        async for raw_message in ws:
                            try:
                                message = json.loads(raw_message)
                                if message.get("type") == "auth_error":
                                    logger.error(f"Server revoked/rejected session: {message.get('message')}")
                                    self._should_run = False
                                    break
                                await self._dispatch_inbound(message)
                            except json.JSONDecodeError:
                                logger.error(f"Invalid JSON received: {str(raw_message)[:100]}")
                            except Exception as e:
                                logger.error(f"Error handling message: {e}")
                    finally:
                        heartbeat_task.cancel()
                        try:
                            await heartbeat_task
                        except asyncio.CancelledError:
                            pass
                        self._connected = False
                        self._ws = None
                        await asyncio.to_thread(self._inbox.mark_ambiguous)

            except Exception as e:
                self._connected = False
                self._ws = None

                if not self._should_run:
                    break

                logger.warning(f"Connection lost: {e}. Reconnecting in {self._reconnect_delay}s...")
                await asyncio.sleep(self._reconnect_delay)
                self._reconnect_delay = min(self._reconnect_delay * 2, self.max_reconnect_delay)

    async def _heartbeat_loop(self):
        """Send periodic heartbeats."""
        while True:
            try:
                await asyncio.sleep(self.heartbeat_interval)
                await self.send({
                    "type": "heartbeat",
                    "device_id": self.device_id,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                })
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Heartbeat error: {e}")

    async def _send_message_ack(self, message_id: str, status: str):
        await self.send({
            "type": "message_ack",
            "acknowledged_message_id": message_id,
            "status": status,
        })

    async def _dispatch_inbound(self, message: dict):
        """Durably claim v1 messages before dispatch and ACK only completed handlers."""
        if message.get("type") == "message_ack":
            if (
                self._protocol_version != 1
                or type(message.get("protocol_version")) is not int
                or message.get("protocol_version") != 1
                or message.get("device_id") != self.device_id
                or not isinstance(message.get("message_id"), str)
                or not isinstance(message.get("occurred_at"), str)
            ):
                logger.warning("Rejected malformed server message acknowledgement")
                return
            acknowledged_id = message.get("acknowledged_message_id")
            if isinstance(acknowledged_id, str) and len(acknowledged_id) <= 64:
                await asyncio.to_thread(self._inbox.acknowledge, acknowledged_id, message.get("status"))
            await self.on_message(message)
            await self._replay_outbound()
            return
        if self._protocol_version != 1 or message.get("type") == "auth_error":
            await self.on_message(message)
            return
        message_id = message.get("message_id")
        if not isinstance(message_id, str) or not message_id or len(message_id) > 64:
            logger.warning("Rejected server message without a valid v1 message_id")
            return
        claim = await asyncio.to_thread(self._inbox.claim, message)
        if claim == "processed":
            await self._send_message_ack(message_id, "duplicate")
            await self._replay_outbound()
            return
        if claim != "new":
            logger.warning("Server message %s is %s; refusing automatic re-execution", message_id, claim)
            await self._send_message_ack(message_id, "uncertain")
            return
        try:
            result = await self.on_message(message)
        except Exception:
            await asyncio.to_thread(self._inbox.mark_uncertain, message_id)
            await self._send_message_ack(message_id, "uncertain")
            raise
        if isinstance(result, asyncio.Future):
            task = asyncio.create_task(self._finish_deferred_inbound(message_id, result))
            self._deferred_tasks.add(task)
            task.add_done_callback(self._deferred_tasks.discard)
            return
        if result is False:
            await asyncio.to_thread(self._inbox.mark_uncertain, message_id)
            await self._send_message_ack(message_id, "uncertain")
            return
        await asyncio.to_thread(self._inbox.complete, message_id)
        await self._send_message_ack(message_id, "processed")
        await self._replay_outbound()

    async def _finish_deferred_inbound(self, message_id: str, task: asyncio.Future):
        try:
            result = await task
            if result is False:
                await asyncio.to_thread(self._inbox.mark_uncertain, message_id)
                await self._send_message_ack(message_id, "uncertain")
                return
            await asyncio.to_thread(self._inbox.complete, message_id)
            await self._send_message_ack(message_id, "processed")
            await self._replay_outbound()
        except Exception:
            logger.exception("Deferred server message %s failed", message_id)
            await asyncio.to_thread(self._inbox.mark_uncertain, message_id)
            await self._send_message_ack(message_id, "uncertain")

    async def _replay_outbound(self):
        """Replay safe receipts and never-attempted messages after reconnect."""
        if not self._ws or not self._connected or self._protocol_version != 1:
            return 0
        messages = await asyncio.to_thread(self._inbox.replayable)
        sent = 0
        for message in messages:
            if not self._connected or self._ws is None:
                break
            await asyncio.to_thread(self._inbox.mark_attempt, message["message_id"])
            try:
                await self._ws.send(json.dumps(message, default=str))
                sent += 1
            except Exception as exc:
                logger.warning("Could not replay outbound message %s: %s", message.get("message_id"), exc)
                self._connected = False
                await asyncio.to_thread(self._inbox.mark_ambiguous)
                break
        return sent

    async def send(self, message: dict) -> bool:
        """Persist v1 outbound frames before sending; ACKs are deliberately not queued."""
        if not self._ws or not self._connected:
            return False
        outbound = dict(message)
        durable = self._protocol_version == 1 and outbound.get("type") not in {"message_ack", "heartbeat"}
        if self._protocol_version == 1:
            outbound.setdefault("protocol_version", 1)
            outbound.setdefault("message_id", str(uuid.uuid4()))
            outbound.setdefault("device_id", self.device_id)
            outbound.setdefault("occurred_at", datetime.now(timezone.utc).isoformat())
        if durable:
            replay_safe = outbound.get("type") in {
                "execution_accepted",
                "tool_response",
                "workspace_approval_response",
                "cancel_ack",
            }
            await asyncio.to_thread(self._inbox.enqueue, outbound, replay_safe=replay_safe)
            await asyncio.to_thread(self._inbox.mark_attempt, outbound["message_id"])
        try:
            await self._ws.send(json.dumps(outbound, default=str))
            return True
        except Exception as e:
            logger.error(f"Send error: {e}")
            self._connected = False
            if durable:
                await asyncio.to_thread(self._inbox.mark_ambiguous)
            return False

    async def disconnect(self):
        """Gracefully disconnect."""
        self._should_run = False
        self._connected = False
        self._protocol_version = 0
        if self._ws:
            try:
                await self._ws.close()
            except Exception:
                pass
            self._ws = None
