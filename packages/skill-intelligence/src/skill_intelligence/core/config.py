"""Platform-aware storage layout and configuration for Skill Intelligence."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict


STORAGE_SUBDIRS = (
    "config",
    "registry",
    "library",
    "versions",
    "installations",
    "security-reports",
    "evaluations",
    "backups",
    "cache",
)


@dataclass
class SkillIntelConfig:
    """Resolved directories and runtime limits for Global Skill Intelligence."""

    home: Path
    max_package_files: int = 200
    max_file_bytes: int = 512 * 1024
    max_package_bytes: int = 10 * 1024 * 1024
    discovery_cache_ttl_seconds: int = 300
    network_timeout_seconds: int = 15
    network_max_retries: int = 2
    extra_local_roots: list[Path] = field(default_factory=list)
    agent_root_overrides: Dict[str, Path] = field(default_factory=dict)

    @property
    def config_dir(self) -> Path:
        return self.home / "config"

    @property
    def registry_dir(self) -> Path:
        return self.home / "registry"

    @property
    def db_path(self) -> Path:
        return self.registry_dir / "registry.db"

    @property
    def library_dir(self) -> Path:
        return self.home / "library"

    @property
    def versions_dir(self) -> Path:
        return self.home / "versions"

    @property
    def installations_dir(self) -> Path:
        return self.home / "installations"

    @property
    def security_reports_dir(self) -> Path:
        return self.home / "security-reports"

    @property
    def evaluations_dir(self) -> Path:
        return self.home / "evaluations"

    @property
    def backups_dir(self) -> Path:
        return self.home / "backups"

    @property
    def cache_dir(self) -> Path:
        return self.home / "cache"

    def ensure_directories(self) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        for sub in STORAGE_SUBDIRS:
            (self.home / sub).mkdir(parents=True, exist_ok=True)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "home": str(self.home),
            "db_path": str(self.db_path),
            "max_package_files": self.max_package_files,
            "max_file_bytes": self.max_file_bytes,
            "max_package_bytes": self.max_package_bytes,
            "discovery_cache_ttl_seconds": self.discovery_cache_ttl_seconds,
            "network_timeout_seconds": self.network_timeout_seconds,
            "network_max_retries": self.network_max_retries,
        }


def resolve_home(override: Path | str | None = None) -> Path:
    if override is not None:
        return Path(override).expanduser().resolve()
    env_home = os.environ.get("FORGE_SKILL_INTEL_HOME", "").strip()
    if env_home:
        return Path(env_home).expanduser().resolve()
    return (Path.home() / ".forge" / "skill-intelligence").resolve()


def load_config(home: Path | str | None = None) -> SkillIntelConfig:
    """Load configuration from ~/.forge/skill-intelligence/config/config.json (if present)."""
    resolved = resolve_home(home)
    cfg = SkillIntelConfig(home=resolved)
    cfg_file = cfg.config_dir / "config.json"
    if cfg_file.is_file():
        try:
            raw = json.loads(cfg_file.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                if isinstance(raw.get("max_package_files"), int) and raw["max_package_files"] > 0:
                    cfg.max_package_files = min(raw["max_package_files"], 2000)
                if isinstance(raw.get("max_file_bytes"), int) and raw["max_file_bytes"] > 0:
                    cfg.max_file_bytes = min(raw["max_file_bytes"], 5 * 1024 * 1024)
                if isinstance(raw.get("max_package_bytes"), int) and raw["max_package_bytes"] > 0:
                    cfg.max_package_bytes = min(raw["max_package_bytes"], 100 * 1024 * 1024)
                if isinstance(raw.get("discovery_cache_ttl_seconds"), int) and raw["discovery_cache_ttl_seconds"] >= 0:
                    cfg.discovery_cache_ttl_seconds = raw["discovery_cache_ttl_seconds"]
                if isinstance(raw.get("network_timeout_seconds"), int) and raw["network_timeout_seconds"] > 0:
                    cfg.network_timeout_seconds = min(raw["network_timeout_seconds"], 60)
                extra = raw.get("extra_local_roots")
                if isinstance(extra, list):
                    cfg.extra_local_roots = [Path(p).expanduser() for p in extra if isinstance(p, str) and p.strip()]
                overrides = raw.get("agent_root_overrides")
                if isinstance(overrides, dict):
                    cfg.agent_root_overrides = {
                        str(k): Path(v).expanduser()
                        for k, v in overrides.items()
                        if isinstance(k, str) and isinstance(v, str) and v.strip()
                    }
        except (OSError, json.JSONDecodeError):
            pass
    return cfg
