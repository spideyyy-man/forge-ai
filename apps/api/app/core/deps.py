"""FastAPI authentication and session dependencies."""

import uuid
from typing import Annotated, Optional
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import decode_token, hash_device_token
from app.models.device import Device, DeviceStatus
from app.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)


async def authenticate_access_token(token: str, db: AsyncSession) -> User:
    """Validate a raw JWT access token and return the active authenticated User.

    Raises ValueError with a safe, non-secret error message on any failure.
    """
    if not token or not token.strip():
        raise ValueError("Missing authentication token")

    payload = decode_token(token.strip())

    if payload.get("type") != "access":
        raise ValueError("Invalid token type")

    user_id_str = payload.get("sub")
    if not user_id_str:
        raise ValueError("Token subject missing")

    try:
        user_uuid = uuid.UUID(str(user_id_str))
    except ValueError as exc:
        raise ValueError("Invalid user identifier in token") from exc

    result = await db.execute(select(User).where(User.id == user_uuid))
    user = result.scalar_one_or_none()
    if not user:
        raise ValueError("User not found")
    if not user.is_active:
        raise ValueError("Inactive user account")

    return user


async def get_current_user(
    db: Annotated[AsyncSession, Depends(get_db)],
    token_auth: Annotated[Optional[HTTPAuthorizationCredentials], Depends(bearer_scheme)],
) -> User:
    """Validate bearer JWT access token and return the authenticated user."""
    if not token_auth or not token_auth.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        return await authenticate_access_token(token_auth.credentials, db)
    except ValueError as exc:
        msg = str(exc)
        if msg == "User not found":
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg) from exc
        if msg == "Inactive user account":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=msg) from exc
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Could not validate credentials: {msg}",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


async def get_current_active_user(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Ensure authenticated user is active."""
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user account",
        )
    return current_user


async def require_active_device(
    db: Annotated[AsyncSession, Depends(get_db)],
    x_device_token: Annotated[Optional[str], Header()] = None,
) -> Device:
    """Validate device authorization token provided in X-Device-Token header."""
    if not x_device_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="X-Device-Token header required for local agent execution",
        )

    token_hash = hash_device_token(x_device_token)
    result = await db.execute(
        select(Device).where(
            Device.auth_token_hash == token_hash,
            Device.status == DeviceStatus.ACTIVE,
        )
    )
    device = result.scalar_one_or_none()

    if not device:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or inactive device credentials",
        )

    return device
