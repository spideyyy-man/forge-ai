"""Conversation schemas."""
from pydantic import BaseModel, Field
from uuid import UUID
from datetime import datetime
from typing import Optional, List, Dict, Any, Literal


WorkMode = Literal["fullstack", "frontend", "backend"]
AgentMode = Literal["autonomous", "review", "plan_only"]
ExecutionMode = Literal["CHAT", "AGENT"]


class ConversationCreate(BaseModel):
    project_id: Optional[UUID] = None
    title: Optional[str] = None
    model_id: Optional[str] = None
    agent_type: Optional[str] = "general"
    work_mode: Optional[WorkMode] = None
    execution_mode: ExecutionMode = "AGENT"


class ConversationResponse(BaseModel):
    id: UUID
    user_id: UUID
    project_id: Optional[UUID] = None
    title: Optional[str] = None
    model_id: Optional[str] = None
    agent_type: Optional[str] = None
    work_mode: Optional[WorkMode] = None
    execution_mode: ExecutionMode = "AGENT"
    status: str
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class MessageCreate(BaseModel):
    # Clients may submit user messages only. Assistant/system/tool records are
    # created exclusively by trusted backend execution components.
    role: Literal["user", "USER"] = "user"
    content: str = Field(..., min_length=1, max_length=200_000)
    model_override: Optional[str] = None
    work_mode: Optional[WorkMode] = None
    agent_mode: Optional[AgentMode] = None
    audit: bool = True  # let a second model review the changes
    execution_mode: Optional[ExecutionMode] = None


class MessageResponse(BaseModel):
    id: UUID
    conversation_id: UUID
    role: str
    content: str
    model_used: Optional[str] = None
    token_count: Optional[int] = None
    tool_calls: Optional[List[Dict[str, Any]]] = None
    tool_results: Optional[List[Dict[str, Any]]] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ConversationResumeRequest(BaseModel):
    acknowledge_ambiguous_side_effect: bool = False
    audit: bool = True
