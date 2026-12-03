"""User-scoped agent runtime registry and heartbeat endpoints.

This API registers and observes runtimes. It deliberately does not launch external
processes or bypass their native permission/sandbox controls.
"""
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.registered_agent import RegisteredAgent, RegisteredAgentStatus
from app.models.user import User
from app.schemas.registered_agent import (
    RegisteredAgentCreate,
    RegisteredAgentHeartbeat,
    RegisteredAgentResponse,
)

router = APIRouter()


async def _owned_agent(agent_id: UUID, user_id: UUID, db: AsyncSession) -> RegisteredAgent:
    result = await db.execute(
        select(RegisteredAgent).where(
            RegisteredAgent.id == agent_id,
            RegisteredAgent.user_id == user_id,
        )
    )
    agent = result.scalar_one_or_none()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent registration not found")
    return agent


@router.post("/", response_model=RegisteredAgentResponse, status_code=status.HTTP_201_CREATED)
async def register_agent(
    data: RegisteredAgentCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Register one runtime identity. Re-registration must use a new explicit API call only once."""
    agent = RegisteredAgent(
        user_id=current_user.id,
        agent_key=data.agent_key,
        display_name=data.display_name.strip(),
        adapter_type=data.adapter_type,
        adapter_version=data.adapter_version,
        status=RegisteredAgentStatus.REGISTERED,
        capabilities=data.capabilities.model_dump(),
        runtime_info=data.runtime_info.model_dump(exclude_none=True),
    )
    db.add(agent)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="An agent with this key is already registered") from exc
    await db.refresh(agent)
    return agent


@router.get("/", response_model=list[RegisteredAgentResponse])
async def list_agents(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(RegisteredAgent)
        .where(RegisteredAgent.user_id == current_user.id)
        .order_by(RegisteredAgent.created_at.desc())
    )
    return result.scalars().all()


@router.get("/{agent_id}", response_model=RegisteredAgentResponse)
async def get_agent(
    agent_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await _owned_agent(agent_id, current_user.id, db)


@router.post("/{agent_id}/heartbeat", response_model=RegisteredAgentResponse)
async def heartbeat_agent(
    agent_id: UUID,
    data: RegisteredAgentHeartbeat,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    agent = await _owned_agent(agent_id, current_user.id, db)
    if agent.status == RegisteredAgentStatus.DISABLED:
        raise HTTPException(status_code=409, detail="Disabled agent registrations cannot heartbeat")
    agent.status = RegisteredAgentStatus(data.status)
    agent.last_seen_at = datetime.now(timezone.utc)
    if data.capabilities is not None:
        agent.capabilities = data.capabilities.model_dump()
    if data.runtime_info is not None:
        agent.runtime_info = data.runtime_info.model_dump(exclude_none=True)
    await db.commit()
    await db.refresh(agent)
    return agent


@router.post("/{agent_id}/enable", response_model=RegisteredAgentResponse)
async def enable_agent(
    agent_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Explicitly re-enable an owner-disabled registration."""
    agent = await _owned_agent(agent_id, current_user.id, db)
    if agent.status != RegisteredAgentStatus.DISABLED:
        raise HTTPException(status_code=409, detail="Agent registration is not disabled")
    agent.status = RegisteredAgentStatus.REGISTERED
    agent.disabled_at = None
    agent.last_seen_at = None
    await db.commit()
    await db.refresh(agent)
    return agent


@router.delete("/{agent_id}", response_model=RegisteredAgentResponse)
async def disable_agent(
    agent_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    agent = await _owned_agent(agent_id, current_user.id, db)
    agent.status = RegisteredAgentStatus.DISABLED
    agent.disabled_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(agent)
    return agent
