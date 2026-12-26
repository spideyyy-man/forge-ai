"""FORGE AI - FastAPI Application"""
import asyncio
import contextlib
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import logging

from app.core.config import settings
from app.core.database import engine, get_db, AsyncSessionLocal
from app.core.deps import authenticate_access_token
from app.core.security import verify_device_token
from app.models.device import Device, DeviceStatus
from app.api import auth, devices, workspaces, projects, providers, conversations, tasks, health, settings as settings_routes, intelligence, skills, skill_intelligence, registered_agents, executions, usage
from app.websocket.manager import connection_manager
from app.websocket.handlers import handle_websocket_message

logger = logging.getLogger(__name__)

WS_AUTH_TIMEOUT_SECONDS = 10.0

# Default local development account. Seeded only when DEBUG is on (and never in
# production) so the web app can sign in automatically on a fresh local machine.
DEV_USER_EMAIL = "dev@forge.local"
DEV_USER_NAME = "dev"
DEV_USER_PASSWORD = "forgedev123"


async def seed_dev_user() -> None:
    """Create the default local dev user if it does not already exist (DEBUG only)."""
    from sqlalchemy import select
    from app.core.database import AsyncSessionLocal
    from app.core.security import hash_password
    from app.models.user import User

    async with AsyncSessionLocal() as db:
        existing = await db.execute(select(User).where(User.email == DEV_USER_EMAIL))
        if existing.scalar_one_or_none():
            return
        db.add(
            User(
                email=DEV_USER_EMAIL,
                username=DEV_USER_NAME,
                hashed_password=hash_password(DEV_USER_PASSWORD),
                is_verified=True,
            )
        )
        await db.commit()
        logger.info("Seeded local development user %s (DEBUG mode)", DEV_USER_EMAIL)


def _run_dev_migrations() -> None:
    """Apply the versioned schema in local development; create_all cannot evolve existing tables."""
    from alembic import command
    from alembic.config import Config

    config_path = Path(__file__).resolve().parent.parent / "alembic.ini"
    command.upgrade(Config(str(config_path)), "head")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan events."""
    settings.validate_security_settings()
    logger.info("FORGE AI Backend starting up...")
    # Use Alembic in development too: create_all only creates missing tables and
    # silently leaves existing tables structurally stale.
    if settings.DEBUG and not settings.is_production:
        try:
            await asyncio.to_thread(_run_dev_migrations)
        except Exception:
            logger.exception("Development database migration failed")
        try:
            await seed_dev_user()
        except Exception as e:
            logger.warning(f"Dev user seed warning: {e}")
    recovery_task = asyncio.create_task(_execution_recovery_loop(), name="execution-lease-recovery")
    litellm_warmup_task = asyncio.create_task(_warm_litellm_runtime(), name="litellm-runtime-warmup")
    yield
    logger.info("FORGE AI Backend shutting down...")
    recovery_task.cancel()
    litellm_warmup_task.cancel()
    for task in (recovery_task, litellm_warmup_task):
        try:
            await task
        except asyncio.CancelledError:
            pass
    await engine.dispose()


async def _warm_litellm_runtime() -> None:
    """Warm LiteLLM in a worker thread so the first model request avoids cold-import latency."""
    try:
        from app.providers.router import litellm

        await asyncio.to_thread(litellm.load)
        logger.info("LiteLLM runtime warmed")
    except Exception:
        # Provider requests can still trigger the lazy load; startup remains available.
        logger.exception("LiteLLM background warmup failed; runtime will load on first provider request")


async def _execution_recovery_loop() -> None:
    """Recover expired device leases and detect abandoned workflows; never replay them.

    Multiple API workers may run this loop. The recovery service's conditional
    database updates make duplicate scans safe without process-local locks.
    """
    from app.agents.execution_recovery import (
        interrupt_stale_workflows,
        recover_expired_execution_leases,
    )

    while True:
        await asyncio.sleep(30)
        try:
            async with AsyncSessionLocal() as db:
                recovered = await recover_expired_execution_leases(db, limit=100)
                interrupted = await interrupt_stale_workflows(db, stale_after_seconds=90, limit=100)
            if recovered:
                logger.info("Recovered %s expired execution runtime lease(s)", len(recovered))
            if interrupted:
                logger.warning("Marked %s abandoned workflow(s) interrupted", len(interrupted))
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Execution lease recovery sweep failed")


app = FastAPI(
    title="FORGE AI",
    description="Multi-model autonomous AI software engineering platform",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS
cors_origins = (
    settings.CORS_ORIGINS
    if isinstance(settings.CORS_ORIGINS, list)
    else (settings.CORS_ORIGINS.split(",") if settings.CORS_ORIGINS else ["http://localhost:3000"])
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Exception handlers
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
    )


# Include routers
app.include_router(usage.router, prefix="/api/usage", tags=["Usage"])
app.include_router(health.router, prefix="/api", tags=["Health"])
app.include_router(auth.router, prefix="/api/auth", tags=["Authentication"])
app.include_router(devices.router, prefix="/api/devices", tags=["Devices"])
app.include_router(workspaces.router, prefix="/api/workspaces", tags=["Workspaces"])
app.include_router(projects.router, prefix="/api/projects", tags=["Projects"])
app.include_router(providers.router, prefix="/api/providers", tags=["Providers"])
app.include_router(conversations.router, prefix="/api/conversations", tags=["Conversations"])
app.include_router(tasks.router, prefix="/api/tasks", tags=["Tasks"])
app.include_router(registered_agents.router, prefix="/api/agents", tags=["Agent Control Plane"])
app.include_router(executions.router, prefix="/api/executions", tags=["Durable Executions"])
app.include_router(settings_routes.router, prefix="/api/settings", tags=["Settings"])
app.include_router(intelligence.router, prefix="/api/intelligence", tags=["Intelligence"])
app.include_router(skills.router, prefix="/api/skills", tags=["Skills"])
app.include_router(skill_intelligence.router, prefix="/v1", tags=["Skill Intelligence v1"])
app.include_router(skill_intelligence.router, prefix="/api/v1", tags=["Skill Intelligence v1"])


# WebSocket endpoints
async def _authenticate_user_websocket(
    websocket: WebSocket,
    expected_user_id: Optional[str] = None,
) -> Optional[str]:
    """Authenticate a frontend user WebSocket via Bearer header or first-frame auth.

    Never accepts tokens in query strings and never logs raw tokens.
    Returns the authenticated user's canonical UUID string, or None after closing.
    """
    # Refuse tokens in query strings so credentials never leak into access logs/history.
    if any(k in websocket.query_params for k in ("token", "access_token", "jwt")):
        await websocket.accept()
        await websocket.send_json({
            "type": "auth_error",
            "message": "Authentication tokens are not permitted in query strings",
        })
        await websocket.close(code=1008, reason="Token in query string")
        return None

    await websocket.accept()

    token: Optional[str] = None
    auth_header = websocket.headers.get("authorization")
    if auth_header and auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
    else:
        try:
            auth_msg = await asyncio.wait_for(
                websocket.receive_json(),
                timeout=WS_AUTH_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            await websocket.send_json({"type": "auth_error", "message": "Authentication timeout"})
            await websocket.close(code=1008, reason="Authentication timeout")
            return None
        except WebSocketDisconnect:
            return None
        except Exception:
            await websocket.send_json({"type": "auth_error", "message": "Invalid authentication payload"})
            await websocket.close(code=1008, reason="Invalid authentication payload")
            return None

        if not isinstance(auth_msg, dict) or auth_msg.get("type") != "auth":
            await websocket.send_json({"type": "auth_error", "message": "First message must be type 'auth'"})
            await websocket.close(code=1008, reason="Authentication required")
            return None
        raw_token = auth_msg.get("token")
        token = raw_token if isinstance(raw_token, str) else None

    if not token:
        await websocket.send_json({"type": "auth_error", "message": "Missing authentication token"})
        await websocket.close(code=1008, reason="Missing token")
        return None

    from app.core.database import AsyncSessionLocal
    try:
        async with AsyncSessionLocal() as db:
            user = await authenticate_access_token(token, db)
    except ValueError as exc:
        await websocket.send_json({"type": "auth_error", "message": str(exc)})
        await websocket.close(code=1008, reason="Authentication failed")
        return None

    authenticated_user_id = str(user.id)
    if expected_user_id is not None and str(expected_user_id) != authenticated_user_id:
        logger.warning(
            "Rejected WebSocket user identity mismatch: path=%s authenticated=%s",
            expected_user_id,
            authenticated_user_id,
        )
        await websocket.send_json({"type": "auth_error", "message": "User identity mismatch"})
        await websocket.close(code=1008, reason="User identity mismatch")
        return None

    return authenticated_user_id


async def _run_user_websocket(websocket: WebSocket, expected_user_id: Optional[str] = None):
    authenticated_user_id = await _authenticate_user_websocket(websocket, expected_user_id=expected_user_id)
    if not authenticated_user_id:
        return

    await connection_manager.connect_user(websocket, authenticated_user_id, already_accepted=True)
    await websocket.send_json({"type": "auth_success", "user_id": authenticated_user_id})
    try:
        while True:
            data = await websocket.receive_json()
            if isinstance(data, dict):
                await handle_websocket_message(data, user_id=authenticated_user_id)
    except WebSocketDisconnect:
        connection_manager.disconnect_user(authenticated_user_id, websocket=websocket)
    except Exception as e:
        logger.error(f"WebSocket error for user {authenticated_user_id}: {e}")
        connection_manager.disconnect_user(authenticated_user_id, websocket=websocket)
        # Returning alone leaves the socket open, so the browser would wait forever instead of reconnecting.
        with contextlib.suppress(Exception):
            await websocket.close(code=1011)


@app.websocket("/ws/user")
async def websocket_user_root(websocket: WebSocket):
    """Authenticated WebSocket endpoint for frontend clients."""
    await _run_user_websocket(websocket, expected_user_id=None)


@app.websocket("/ws/user/{user_id}")
async def websocket_user(websocket: WebSocket, user_id: str):
    """Authenticated WebSocket endpoint for frontend clients (validates path user_id against JWT)."""
    await _run_user_websocket(websocket, expected_user_id=user_id)


@app.websocket("/ws/agent")
async def websocket_agent(websocket: WebSocket):
    """WebSocket endpoint for local workspace agents."""
    # Authenticate the agent connection
    await websocket.accept()
    device_id = None
    authenticated = False
    try:
        # First message should be authentication within timeout
        try:
            auth_msg = await asyncio.wait_for(
                websocket.receive_json(),
                timeout=WS_AUTH_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            await websocket.send_json({"type": "auth_error", "message": "Authentication timeout"})
            await websocket.close(code=1008, reason="Authentication timeout")
            return

        if not isinstance(auth_msg, dict):
            await websocket.send_json({"type": "auth_error", "message": "Invalid auth payload"})
            await websocket.close(code=1008, reason="Invalid auth payload")
            return

        device_id = auth_msg.get("device_id")
        auth_token = auth_msg.get("auth_token")
        offered_versions = auth_msg.get("protocol_versions")
        if offered_versions is None:
            negotiated_protocol_version = 0  # Legacy clients remain supported during migration.
        elif (
            not isinstance(offered_versions, list)
            or not offered_versions
            or any(type(version) is not int for version in offered_versions)
        ):
            await websocket.send_json({"type": "auth_error", "message": "Invalid protocol version list"})
            await websocket.close(code=1008, reason="Invalid protocol versions")
            return
        else:
            supported_versions = {1}
            compatible = supported_versions.intersection(offered_versions)
            if not compatible:
                await websocket.send_json({"type": "auth_error", "message": "No supported protocol version"})
                await websocket.close(code=1008, reason="Unsupported protocol version")
                return
            negotiated_protocol_version = max(compatible)

        if not device_id or not auth_token:
            await websocket.send_json({"type": "auth_error", "message": "Missing credentials"})
            await websocket.close(code=1008, reason="Missing credentials")
            return

        # The device_id arrives as a string; coerce it to UUID for the typed column.
        import uuid as _uuid
        try:
            device_uuid = _uuid.UUID(str(device_id))
        except (ValueError, TypeError):
            await websocket.send_json({"type": "auth_error", "message": "Invalid device id"})
            await websocket.close(code=1008, reason="Invalid device id")
            return

        # Validate auth_token against stored hash using db session
        from app.core.database import AsyncSessionLocal
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            result = await db.execute(select(Device).where(Device.id == device_uuid))
            device = result.scalar_one_or_none()

        if not device:
            await websocket.send_json({"type": "auth_error", "message": "Device not found"})
            await websocket.close(code=1008, reason="Device not found")
            return
        if device.status == DeviceStatus.REVOKED:
            await websocket.send_json({"type": "auth_error", "message": "Device revoked"})
            await websocket.close(code=1008, reason="Device revoked")
            return
        if not device.auth_token_hash or not verify_device_token(auth_token, device.auth_token_hash):
            await websocket.send_json({"type": "auth_error", "message": "Invalid auth token"})
            await websocket.close(code=1008, reason="Invalid auth token")
            return

        canonical_device_id = str(device.id)
        device_id = canonical_device_id
        await connection_manager.connect_device(
            websocket,
            canonical_device_id,
            protocol_version=negotiated_protocol_version,
        )
        authenticated = True
        await websocket.send_json({
            "type": "auth_success",
            "message": "Connected",
            "protocol_version": negotiated_protocol_version,
        })
        while True:
            data = await websocket.receive_json()
            if isinstance(data, dict):
                await handle_websocket_message(data, device_id=canonical_device_id)
    except WebSocketDisconnect:
        if authenticated and device_id:
            await connection_manager.mark_device_disconnected(device_id, websocket=websocket)
    except Exception as e:
        logger.error(f"WebSocket error for agent: {e}")
        if authenticated and device_id:
            await connection_manager.mark_device_disconnected(device_id, websocket=websocket)
        # Returning alone leaves the socket open, so the agent would wait forever instead of reconnecting.
        with contextlib.suppress(Exception):
            await websocket.close(code=1011)
