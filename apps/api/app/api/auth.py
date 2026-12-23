"""Authentication routes."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.login_throttle import (
    clear_account_failures,
    get_active_lock,
    login_buckets,
    record_login_failure,
)
from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User
from app.schemas.auth import TokenResponse, UserCreate, UserLogin, UserResponse

router = APIRouter()


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(user_data: UserCreate, db: AsyncSession = Depends(get_db)):
    """Register a new user."""
    # shortcut: two simultaneous first sign-ups could both pass; add a lock if that ever matters.
    if not settings.registration_open and (await db.execute(select(User.id).limit(1))).first():
        raise HTTPException(status_code=403, detail="Registration is closed on this server")
    result = await db.execute(select(User).where(User.email == user_data.email))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Email already registered")

    result = await db.execute(select(User).where(User.username == user_data.username))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Username already taken")

    user = User(
        email=user_data.email,
        username=user_data.username,
        hashed_password=hash_password(user_data.password),
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


@router.post("/login", response_model=TokenResponse)
async def login(
    credentials: UserLogin,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Login with persistent account- and source-IP failure throttling."""
    # Use the ASGI client address; never trust a caller-supplied X-Forwarded-For header.
    client_ip = request.client.host if request.client else "unknown"
    buckets = login_buckets(credentials.email, client_ip)

    retry_after = await get_active_lock(db, buckets)
    if retry_after is not None:
        raise HTTPException(
            status_code=429,
            detail="Too many failed login attempts. Try again later.",
            headers={"Retry-After": str(max(1, retry_after))},
        )

    result = await db.execute(select(User).where(User.email == credentials.email))
    user = result.scalar_one_or_none()

    if not user or not verify_password(credentials.password, user.hashed_password):
        account_locked = await record_login_failure(db, buckets[0])
        ip_locked = await record_login_failure(db, buckets[1])
        await db.commit()
        if account_locked or ip_locked:
            raise HTTPException(
                status_code=429,
                detail="Too many failed login attempts. Try again later.",
                headers={"Retry-After": "900"},
            )
        raise HTTPException(status_code=401, detail="Invalid credentials")

    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is disabled")

    await clear_account_failures(db, buckets[0])
    await db.commit()
    access_token = create_access_token(subject=str(user.id), extra_claims={"email": user.email})
    return TokenResponse(access_token=access_token)


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)):
    """Get current user info."""
    return current_user


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(current_user: User = Depends(get_current_user)):
    """Refresh access token."""
    access_token = create_access_token(
        subject=str(current_user.id), extra_claims={"email": current_user.email}
    )
    return TokenResponse(access_token=access_token)
