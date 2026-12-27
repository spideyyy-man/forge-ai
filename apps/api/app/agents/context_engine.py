"""Shared, scope-aware context assembly for Forge agent requests.

This service prepares bounded reference context. It does not execute tools, select
permissions, mutate memory outside the existing compaction store, or choose a model.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import asdict, dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ContextSource:
    source_id: str
    scope: str
    trust: str
    status: str
    chars: int = 0
    detail: str | None = None


@dataclass
class ContextBundle:
    """Prepared model context plus a content-free provenance manifest."""

    prompt: str
    workspace_path: str
    project_instructions: str
    project_memory: str
    skill_instructions: str
    active_skills: list[str]
    verification_commands: list[dict[str, str]]
    repo_context: str
    context_window: int
    context_budget: Any
    sources: list[ContextSource]
    compact_after_response: Any = None

    def manifest(self) -> list[dict[str, Any]]:
        return [asdict(source) for source in self.sources]


async def prepare_agent_context(
    *,
    db: AsyncSession,
    conversation_id: UUID,
    user_id: str,
    prompt: str,
    project: Any,
    workspace_path: str,
    project_memory_extra: str = "",
    user_settings: dict[str, Any] | None = None,
    requested_work_mode: str | None = None,
    model_candidates: list[dict[str, Any]] | None = None,
    model_id: str | None = None,
    local_only: bool = False,
    configured_keys: dict[str, Any] | None = None,
    include_repository: bool = True,
) -> ContextBundle:
    """Assemble existing project, skill, repository, and conversation sources.

    Source adapters retain their existing ownership checks and bounds. This function
    only composes their output and records provenance; it does not grant capabilities.
    """
    from app.core.project_settings import build_project_task_context
    from app.skills.library import write_enabled_skills
    from app.skills.runtime import enabled_skill_ids, load_project_skills

    settings = user_settings if isinstance(user_settings, dict) else {}
    preferences = settings.get("skill_preferences")
    preferences = preferences if isinstance(preferences, dict) else {}
    enabled_ids = preferences.get("enabled_skill_ids", [])
    enabled_ids = enabled_ids if isinstance(enabled_ids, list) else []
    reviewed = preferences.get("reviewed", {})
    reviewed = reviewed if isinstance(reviewed, dict) else {}
    rejected_ids = [
        skill_id for skill_id, record in reviewed.items()
        if isinstance(record, dict) and record.get("decision") == "rejected"
    ]

    project_instructions = ""
    project_memory = project_memory_extra or ""
    skill_instructions = ""
    active_skills: list[str] = []
    verification_commands: list[dict[str, str]] = []
    effective_workspace = workspace_path
    sources: list[ContextSource] = []

    if project is not None:
        project_context = build_project_task_context(
            project_name=project.name,
            project_root=project.root_path,
            raw_settings=project.settings if isinstance(project.settings, dict) else {},
            requested_work_mode=requested_work_mode,
        )
        effective_workspace = project_context["workspace_path"]
        project_instructions = project_context["project_instructions"]
        project_memory = "\n\n".join(
            part for part in (project_context["project_memory"], project_memory) if part
        )
        verification_commands = project_context.get("verification_commands") or []
        await write_enabled_skills(db, user_id, [*enabled_ids, *enabled_skill_ids(project.settings)])
        skill_context = load_project_skills(
            project.settings if isinstance(project.settings, dict) else {},
            prompt,
            project.root_path,
            user_id=str(user_id),
            global_enabled_ids=enabled_ids,
            blocked_skill_ids=rejected_ids,
        )
        skill_instructions = skill_context.get("instructions") or ""
        active_skills = skill_context.get("skill_ids") or []

    if project_instructions:
        sources.append(ContextSource("project.instructions", "project", "trusted-user-config", "included", len(project_instructions)))
    if project_memory:
        sources.append(ContextSource("project.memory", "project", "approved-reference", "included", len(project_memory)))
    if skill_instructions:
        sources.append(ContextSource(
            "skills.selected", "project-or-user", "untrusted-guidance", "included",
            len(skill_instructions), detail=",".join(active_skills[:4]),
        ))
    elif project is not None:
        sources.append(ContextSource("skills.selected", "project-or-user", "untrusted-guidance", "empty"))

    candidates = model_candidates or []
    try:
        from app.agents.conversation_compaction import resolve_context_window
        context_window = resolve_context_window(candidates, model_id)
    except Exception:
        logger.warning("Could not resolve model context window; using conservative 32K budget")
        context_window = 32_000

    repo_context = ""
    repo_budget = 0
    if include_repository:
        try:
            from app.agents.context import build_repo_context, repository_context_budget
            fixed_context = "\n".join((project_instructions, project_memory, skill_instructions))
            repo_budget = repository_context_budget(context_window, prompt, fixed_context)
            repo_context = await asyncio.to_thread(
                build_repo_context, effective_workspace, prompt, repo_budget,
            )
            logger.info(
                "Context engine retrieved repository evidence: %s tokens budget, %s chars",
                repo_budget, len(repo_context),
            )
        except Exception:
            logger.exception("Repository context retrieval failed; continuing without repository evidence")
    else:
        sources.append(ContextSource(
            "repository.task_evidence", "workspace", "untrusted-reference", "disabled",
        ))
    sources.append(ContextSource(
        "context.budget", "request", "system-metadata", "applied",
        detail=f"context_window={context_window}; repository_budget_tokens={repo_budget}",
    ))
    if include_repository:
        sources.append(ContextSource(
            "repository.task_evidence", "workspace", "untrusted-reference",
            "included" if repo_context else "unavailable", len(repo_context),
        ))

    from app.agents.conversation_compaction import prepare_conversation_context, _summary_prompt
    from app.providers.registry import ModelCapability
    from app.providers.router import RouterPolicy, model_router

    compaction_candidates = [
        ModelCapability(**{
            key: value for key, value in item.items()
            if key in ModelCapability.model_fields
        })
        for item in candidates
    ]

    async def summarize_history(prior_summary, older_messages):
        result = await model_router.execute_completion(
            messages=_summary_prompt(prior_summary, older_messages),
            tools=None,
            policy=RouterPolicy.LOCAL_ONLY if local_only else RouterPolicy.QUALITY,
            configured_keys=configured_keys or {},
            candidates=compaction_candidates or None,
            local_only=local_only,
            allowed_providers=["OLLAMA"] if local_only else (list((configured_keys or {}).keys()) or None),
            preferred_model=model_id,
        )
        if not result.get("success"):
            raise RuntimeError(result.get("error") or "No provider could compact conversation history")
        return result["response"].choices[0].message.content

    fixed_context = "\n".join((repo_context, project_instructions, project_memory, skill_instructions))
    try:
        history = await prepare_conversation_context(
            db,
            conversation_id,
            prompt,
            summarize=None,
            context_window=context_window,
            repo_context=fixed_context,
        )
        if history.get("context"):
            prompt = (
                history["context"]
                + "\n\n=== CURRENT USER REQUEST (AUTHORITATIVE) ===\n"
                + prompt
            )
        if history.get("context"):
            sources.append(ContextSource(
                "conversation.summary_and_recent_turns", "conversation",
                "untrusted-reference", "included", len(history["context"]),
            ))
        else:
            sources.append(ContextSource(
                "conversation.summary_and_recent_turns", "conversation",
                "untrusted-reference", "empty",
            ))
        if history.get("compacted"):
            logger.info(
                "Compacted conversation %s: %s messages covered",
                conversation_id, history.get("covered_message_count"),
            )
    except Exception:
        logger.exception("Could not prepare conversation memory; continuing with current request")
        await db.rollback()
        sources.append(ContextSource(
            "conversation.summary_and_recent_turns", "conversation",
            "untrusted-reference", "unavailable",
        ))

    async def compact_after_response():
        if not compaction_candidates:
            return None
        return await prepare_conversation_context(
            db,
            conversation_id,
            "",
            summarize=summarize_history,
            context_window=context_window,
            repo_context=fixed_context,
        )

    return ContextBundle(
        prompt=prompt,
        workspace_path=effective_workspace,
        project_instructions=project_instructions,
        project_memory=project_memory,
        skill_instructions=skill_instructions,
        active_skills=active_skills,
        verification_commands=verification_commands,
        repo_context=repo_context,
        context_window=context_window,
        context_budget=repo_budget,
        sources=sources,
        compact_after_response=compact_after_response if compaction_candidates else None,
    )
