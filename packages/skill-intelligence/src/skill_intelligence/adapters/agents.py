"""Concrete agent adapters for Claude Code, Antigravity, Gemini CLI, Codex, and Forge."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from skill_intelligence.adapters.base import SkillAdapter
from skill_intelligence.core.config import SkillIntelConfig


class ClaudeAdapter(SkillAdapter):
    agent_id = "claude"
    display_name = "Claude Code"

    def default_root_path(self) -> Path:
        return Path.home() / ".claude" / "skills"

    def get_capabilities(self) -> Dict[str, Any]:
        return {
            "supports_install": True,
            "supports_update": True,
            "supports_rollback": True,
            "supports_verify": True,
            "supports_adopt": True,
            "supports_symlinks": True,
            "manifest_file": "SKILL.md",
            "scope": "user_global",
            "notes": "Claude Code user skill mirror (~/.claude/skills).",
        }


class AntigravityAdapter(SkillAdapter):
    agent_id = "antigravity"
    display_name = "Antigravity"

    def default_root_path(self) -> Path:
        return Path.home() / ".gemini" / "config" / "skills"

    def get_capabilities(self) -> Dict[str, Any]:
        return {
            "supports_install": True,
            "supports_update": True,
            "supports_rollback": True,
            "supports_verify": True,
            "supports_adopt": True,
            "supports_symlinks": True,
            "manifest_file": "SKILL.md",
            "scope": "user_global",
            "notes": "Antigravity skill directory (~/.gemini/config/skills), distinct from native Gemini CLI.",
        }


class GeminiCliAdapter(SkillAdapter):
    agent_id = "gemini_cli"
    display_name = "Gemini CLI"

    def default_root_path(self) -> Path:
        return Path.home() / ".gemini" / "skills"

    def get_capabilities(self) -> Dict[str, Any]:
        return {
            "supports_install": True,
            "supports_update": True,
            "supports_rollback": True,
            "supports_verify": True,
            "supports_adopt": True,
            "supports_symlinks": True,
            "manifest_file": "SKILL.md",
            "scope": "user_global",
            "notes": "Native Gemini CLI skill directory (~/.gemini/skills), distinct from Antigravity.",
        }


class CodexAdapter(SkillAdapter):
    agent_id = "codex"
    display_name = "Codex"

    def default_root_path(self) -> Path:
        return Path.home() / ".codex" / "skills"

    def get_capabilities(self) -> Dict[str, Any]:
        return {
            "supports_install": True,
            "supports_update": True,
            "supports_rollback": True,
            "supports_verify": True,
            "supports_adopt": True,
            "supports_symlinks": True,
            "manifest_file": "SKILL.md",
            "scope": "user_global",
            "notes": "OpenAI Codex user skill directory (~/.codex/skills); skips internal .system directory.",
        }


class ForgeRuntimeAdapter(SkillAdapter):
    agent_id = "forge"
    display_name = "Forge Runtime"

    def default_root_path(self) -> Path:
        return self.config.library_dir

    def get_capabilities(self) -> Dict[str, Any]:
        return {
            "supports_install": True,
            "supports_update": True,
            "supports_rollback": True,
            "supports_verify": True,
            "supports_adopt": True,
            "supports_symlinks": False,
            "manifest_file": "SKILL.md",
            "scope": "canonical_library",
            "notes": "Forge AI canonical global skill library (~/.forge/skill-intelligence/library).",
        }


ADAPTER_CLASSES = (
    ClaudeAdapter,
    AntigravityAdapter,
    GeminiCliAdapter,
    CodexAdapter,
    ForgeRuntimeAdapter,
)


def build_adapters(
    config: SkillIntelConfig,
    overrides: Optional[Dict[str, Path]] = None,
) -> Dict[str, SkillAdapter]:
    merged: Dict[str, Path] = dict(config.agent_root_overrides)
    if overrides:
        merged.update(overrides)
    adapters: Dict[str, SkillAdapter] = {}
    for cls in ADAPTER_CLASSES:
        override = merged.get(cls.agent_id)
        adapters[cls.agent_id] = cls(config, root_override=override)
    return adapters


def list_adapter_ids() -> List[str]:
    return [cls.agent_id for cls in ADAPTER_CLASSES]
