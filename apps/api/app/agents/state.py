"""Agent state schema for LangGraph workflows."""
from typing import List, Dict, Any, Optional, Annotated
from typing_extensions import TypedDict
import operator


class AgentExecutionState(TypedDict):
    task_id: str
    execution_id: Optional[str]
    user_id: str
    device_id: Optional[str]
    workspace_path: str
    project_root: Optional[str]
    project_name: Optional[str]
    agent_mode: Optional[str]  # autonomous | review | plan_only (enforced in trusted backend code)
    configured_keys: Optional[Dict[str, Any]]  # provider -> list[str] of keys (rotation)
    privacy_mode: Optional[str]  # CLOUD_ASSISTED | LOCAL_ONLY (enforced outside the model)
    approval_policy: Optional[Dict[str, str]]  # op-class -> auto|approve (enforced in the loop)
    verification_commands: Optional[List[Dict[str, str]]]
    repo_context: Optional[str]
    context_manifest: Optional[List[Dict[str, Any]]]
    project_memory: Optional[str]
    project_instructions: Optional[str]
    skill_instructions: Optional[str]
    active_skills: Optional[List[str]]
    evidence: Annotated[List[Dict[str, Any]], operator.add]
    model_candidates: Optional[List[Dict[str, str]]]
    preferred_model: Optional[str]
    model_used: Optional[str]
    provider: Optional[str]
    fallback_attempts: Optional[int]
    forge_checkpoint_id: Optional[str]
    description: str
    status: str
    plan: List[str]
    plan_source: Optional[str]
    current_step_index: int
    messages: Annotated[List[Dict[str, Any]], operator.add]
    modified_files: Annotated[List[str], operator.add]
    executed_commands: Annotated[List[Dict[str, Any]], operator.add]
    blocked_writes: List[str]
    undo_buffer: Annotated[List[Dict[str, Any]], operator.add]  # per-file {path, old_content, was_created} for rollback
    diagnostics: Optional[Dict[str, Any]]
    error: Optional[str]
    repair_context: Optional[str]  # test-failure output fed into the next coding pass
    verification_passed: bool
    verification_status: Optional[str]
    retry_count: int
    max_retries: int
    audit_enabled: bool  # the user's choice for this run
    audit: Optional[Dict[str, Any]]  # latest auditor verdict
    audit_rounds: int
    audit_requests_fix: bool
    pass_changed_files: Optional[bool]  # did the latest coding pass edit a file or run a command
