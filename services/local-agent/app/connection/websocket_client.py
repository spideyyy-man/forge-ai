"""WebSocket client with auto-reconnect and heartbeat."""
import asyncio
import json
import logging
import uuid
from typing import Optional, Callable, Awaitable
from datetime import datetime, timezone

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
                                await self.on_message(message)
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

    async def send(self, message: dict):
        """Send a message using the negotiated device protocol envelope."""
        if self._ws and self._connected:
            try:
                outbound = dict(message)
                if self._protocol_version == 1:
                    outbound.setdefault("protocol_version", 1)
                    outbound.setdefault("message_id", str(uuid.uuid4()))
                    outbound.setdefault("device_id", self.device_id)
                    outbound.setdefault("occurred_at", datetime.now(timezone.utc).isoformat())
                await self._ws.send(json.dumps(outbound, default=str))
            except Exception as e:
                logger.error(f"Send error: {e}")
                self._connected = False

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
