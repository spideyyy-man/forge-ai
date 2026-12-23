"""Canonical project settings normalization and Full Stack task-context builder.

Provides a single canonical schema for project settings (Full Stack workstreams,
project-wide instructions, and shared project memory) while remaining backward
compatible with legacy ``full_stack`` / ``path`` / ``system_prompt`` / ``shared_memory``
records.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from app.core.client_paths import path_rules

logger = logging.getLogger(__name__)

VALID_WORK_MODES = ("fullstack", "frontend", "backend")

MEMORY_FIELDS: Tuple[Tuple[str, str], ...] = (
    ("architecture_decisions", "Architecture decisions"),
    ("api_contracts", "API contracts"),
    ("data_models", "Data models"),
    ("conventions", "Conventions"),
    ("constraints", "Known constraints"),
)

_ABS_WIN_RE = re.compile(r"^[A-Za-z]:")


def _clean_str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def is_safe_relative_workstream_path(value: str) -> bool:
    """Return True iff ``value`` is a safe project-relative directory path (no traversal or absolute root)."""
    raw = (value or "").strip()
    if not raw or raw == ".":
        return True
    if raw.startswith(("/", "\\")) or _ABS_WIN_RE.match(raw):
        return False
    parts = [p for p in re.split(r"[\\/]+", raw) if p]
    if any(p == ".." for p in parts):
        return False
    if any("\x00" in p or ":" in p for p in parts):
        return False
    return True


def _normalize_workstream(
    canonical_ws: Any,
    legacy_ws: Any,
    default_rel_path: str,
) -> Dict[str, Any]:
    c = canonical_ws if isinstance(canonical_ws, dict) else {}
    l = legacy_ws if isinstance(legacy_ws, dict) else {}

    rel_path = _clean_str(c.get("relative_path")) or _clean_str(c.get("path")) or _clean_str(l.get("relative_path")) or _clean_str(l.get("path")) or default_rel_path
    role_instructions = (
        _clean_str(c.get("role_instructions"))
        or _clean_str(c.get("system_prompt"))
        or _clean_str(l.get("role_instructions"))
        or _clean_str(l.get("system_prompt"))
    )

    return {
        "relative_path": rel_path,
        "install_command": _clean_str(c.get("install_command")) or _clean_str(l.get("install_command")),
        "dev_command": _clean_str(c.get("dev_command")) or _clean_str(l.get("dev_command")),
        "build_command": _clean_str(c.get("build_command")) or _clean_str(l.get("build_command")),
        "test_command": _clean_str(c.get("test_command")) or _clean_str(l.get("test_command")),
        "role_instructions": role_instructions,
        "status": _clean_str(c.get("status")) or _clean_str(l.get("status")) or "configured",
    }


def normalize_project_settings(raw_settings: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Normalize canonical and legacy project settings without discarding unrelated keys.

    Canonical keys returned:
    - ``is_fullstack``: bool
    - ``fullstack``: ``{default_role, frontend, backend}`` with ``relative_path`` and ``role_instructions``
    - ``instructions``: str
    - ``memory``: ``{architecture_decisions, api_contracts, data_models, conventions, constraints}``
    - ``legacy_shared_memory`` (preserved only if legacy ``full_stack.shared_memory`` text existed)
    """
    base: Dict[str, Any] = dict(raw_settings) if isinstance(raw_settings, dict) else {}

    canonical_fs = base.get("fullstack") if isinstance(base.get("fullstack"), dict) else {}
    legacy_fs = base.get("full_stack") if isinstance(base.get("full_stack"), dict) else {}

    if "is_fullstack" in base:
        is_fullstack = bool(base.get("is_fullstack"))
    elif "enabled" in canonical_fs:
        is_fullstack = bool(canonical_fs.get("enabled"))
    elif "enabled" in legacy_fs:
        is_fullstack = bool(legacy_fs.get("enabled"))
    else:
        is_fullstack = False

    default_role = (
        _clean_str(canonical_fs.get("default_role")).lower()
        or _clean_str(legacy_fs.get("default_role")).lower()
        or "fullstack"
    )
    if default_role not in VALID_WORK_MODES:
        default_role = "fullstack"

    frontend = _normalize_workstream(canonical_fs.get("frontend"), legacy_fs.get("frontend"), "frontend")
    backend = _normalize_workstream(canonical_fs.get("backend"), legacy_fs.get("backend"), "backend")

    raw_memory = base.get("memory") if isinstance(base.get("memory"), dict) else {}
    memory = {key: _clean_str(raw_memory.get(key)) for key, _ in MEMORY_FIELDS}

    legacy_shared_memory = _clean_str(legacy_fs.get("shared_memory")) or _clean_str(base.get("legacy_shared_memory"))
    if legacy_shared_memory and not memory["architecture_decisions"] and not any(memory.values()):
        memory["architecture_decisions"] = legacy_shared_memory

    instructions = _clean_str(base.get("instructions"))

    # Write canonical fields while preserving all unrelated keys (repository_map, indexing_state, etc.).
    normalized = dict(base)
    normalized.pop("full_stack", None)
    normalized["is_fullstack"] = is_fullstack
    normalized["fullstack"] = {
        "default_role": default_role,
        "frontend": frontend,
        "backend": backend,
    }
    normalized["instructions"] = instructions
    normalized["memory"] = memory
    if legacy_shared_memory:
        normalized["legacy_shared_memory"] = legacy_shared_memory

    return normalized


def format_shared_memory(normalized_settings: Dict[str, Any]) -> str:
    """Format canonical shared memory (plus any distinct legacy shared memory) into readable text."""
    memory = normalized_settings.get("memory") if isinstance(normalized_settings.get("memory"), dict) else {}
    sections: List[str] = []
    for key, label in MEMORY_FIELDS:
        val = _clean_str(memory.get(key))
        if val:
            sections.append(f"{label}:\n{val}")

    legacy_mem = _clean_str(normalized_settings.get("legacy_shared_memory"))
    if legacy_mem and legacy_mem not in "\n".join(sections):
        sections.append(f"Shared project notes:\n{legacy_mem}")

    return "\n\n".join(sections).strip()


def resolve_workstream_workspace_path(project_root: str, relative_path: str) -> Tuple[str, Optional[str]]:
    """Safely resolve a workstream folder inside ``project_root`` preventing traversal/escape.

    Returns ``(resolved_path, warning_or_none)``. Falls back to ``project_root`` on invalid path.
    """
    paths = path_rules(project_root)
    abs_root = paths.realpath(paths.abspath(project_root))
    rel = (relative_path or "").strip()
    if not rel or rel == ".":
        return abs_root, None
    if not is_safe_relative_workstream_path(rel):
        return abs_root, f"Rejected unsafe workstream path '{rel}'; using project root."

    candidate = paths.realpath(paths.abspath(paths.join(abs_root, rel)))
    try:
        within = paths.normcase(paths.commonpath([abs_root, candidate])) == paths.normcase(abs_root)
    except ValueError:
        within = False

    if not within:
        return abs_root, f"Workstream path '{rel}' escapes project root; using project root."
    return candidate, None


def build_project_task_context(
    project_name: str,
    project_root: str,
    raw_settings: Optional[Dict[str, Any]],
    requested_work_mode: Optional[str] = None,
) -> Dict[str, Any]:
    """Resolve effective workspace path, instructions, and shared memory for an agent run."""
    normalized = normalize_project_settings(raw_settings)
    is_fullstack = bool(normalized.get("is_fullstack"))
    fs = normalized.get("fullstack") or {}

    requested = _clean_str(requested_work_mode).lower()
    if requested in VALID_WORK_MODES:
        effective_mode = requested
    else:
        effective_mode = _clean_str(fs.get("default_role")).lower() or "fullstack"
        if effective_mode not in VALID_WORK_MODES:
            effective_mode = "fullstack"

    paths = path_rules(project_root)
    workspace_path = paths.realpath(paths.abspath(project_root))
    scope_warning: Optional[str] = None

    instruction_parts: List[str] = []
    if project_name:
        instruction_parts.append(f"Project: {project_name}")

    project_wide_instructions = _clean_str(normalized.get("instructions"))
    if project_wide_instructions:
        instruction_parts.append(f"Project-wide instructions:\n{project_wide_instructions}")

    if is_fullstack:
        instruction_parts.append(f"Selected work mode: {effective_mode}")
        role_configs = {
            "frontend": fs.get("frontend") if isinstance(fs.get("frontend"), dict) else {},
            "backend": fs.get("backend") if isinstance(fs.get("backend"), dict) else {},
        }

        if effective_mode in ("frontend", "backend"):
            rel_path = _clean_str(role_configs[effective_mode].get("relative_path")) or effective_mode
            workspace_path, scope_warning = resolve_workstream_workspace_path(project_root, rel_path)
            if scope_warning:
                logger.warning(scope_warning)
            selected_roles = (effective_mode,)
        else:
            # Full Stack mode keeps the full project root and exposes both workstreams.
            selected_roles = ("frontend", "backend")

        for role_name in selected_roles:
            cfg = role_configs[role_name]
            rel_path = _clean_str(cfg.get("relative_path")) or role_name
            root_note = (
                f"{rel_path} (workspace is scoped to this workstream directory)"
                if effective_mode == role_name and effective_mode in ("frontend", "backend") and not scope_warning
                else rel_path
            )
            instruction_parts.append(
                f"{role_name.upper()} WORKSTREAM\n"
                f"Folder: {root_note}\n"
                f"Role instructions: {_clean_str(cfg.get('role_instructions')) or '(none configured)'}\n"
                f"Build commands (guidance only — require Forge approval before execution):\n"
                f"install={_clean_str(cfg.get('install_command')) or '(not set)'}\n"
                f"dev={_clean_str(cfg.get('dev_command')) or '(not set)'}\n"
                f"build={_clean_str(cfg.get('build_command')) or '(not set)'}\n"
                f"test={_clean_str(cfg.get('test_command')) or '(not set)'}"
            )

    shared_memory = format_shared_memory(normalized)

    verification_commands: List[Dict[str, str]] = []
    if is_fullstack:
        role_configs = {
            "frontend": fs.get("frontend") if isinstance(fs.get("frontend"), dict) else {},
            "backend": fs.get("backend") if isinstance(fs.get("backend"), dict) else {},
        }
        roles_for_verify = (effective_mode,) if effective_mode in ("frontend", "backend") else ("backend", "frontend")
        for role_name in roles_for_verify:
            cfg = role_configs[role_name]
            rel_path = _clean_str(cfg.get("relative_path")) or role_name
            role_cwd, _ = resolve_workstream_workspace_path(project_root, rel_path)
            test_cmd = _clean_str(cfg.get("test_command"))
            build_cmd = _clean_str(cfg.get("build_command"))
            if test_cmd or build_cmd:
                verification_commands.append({
                    "role": role_name,
                    "cwd": role_cwd,
                    "test_command": test_cmd,
                    "build_command": build_cmd,
                })

    return {
        "workspace_path": workspace_path,
        "work_mode": effective_mode if is_fullstack else "default",
        "project_instructions": "\n\n".join(instruction_parts).strip(),
        "project_memory": shared_memory,
        "scope_warning": scope_warning,
        "normalized_settings": normalized,
        "verification_commands": verification_commands,
    }
