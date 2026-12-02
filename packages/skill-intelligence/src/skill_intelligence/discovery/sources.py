"""Multi-source skill discovery: local agent roots, Git repos, skills.sh, and ZIP."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from skill_intelligence.adapters.base import (
    SkillAdapter,
    is_excluded_skill_name,
    read_managed_marker,
)
from skill_intelligence.core.config import SkillIntelConfig
from skill_intelligence.core.hashing import (
    compute_directory_fingerprint,
    compute_package_digest,
    is_symlink_or_junction,
    slugify_skill_id,
)
from skill_intelligence.core.models import InstallationRecord, SourceRecord, utc_now_iso
from skill_intelligence.distribution.manager import DistributionManager, _extract_skill_metadata
from skill_intelligence.registry.repository import SkillRepository


ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
SKILLS_SH_LINE_RE = re.compile(
    r"([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[A-Za-z0-9_.-]+)"
)


def _strip_ansi(text: str) -> str:
    return ANSI_ESCAPE_RE.sub("", text or "")


class LocalRootDiscovery:
    """Read-only discovery across detected agent environments and configured local directories."""

    def __init__(
        self,
        config: SkillIntelConfig,
        repo: SkillRepository,
        distributor: DistributionManager,
        adapters: Dict[str, SkillAdapter],
    ):
        self.config = config
        self.repo = repo
        self.distributor = distributor
        self.adapters = adapters

    def scan_agents_and_roots(
        self,
        *,
        extra_roots: Optional[Sequence[Path]] = None,
        materialize_vault: bool = False,
        run_security_scan: bool = False,
        actor: str = "discovery",
        use_incremental_cache: bool = True,
    ) -> Dict[str, Any]:
        """Discover all skills across agent roots and optional local directories without mutating unmanaged copies.

        Uses single-pass directory traversal, stat-fingerprint validation cache, and a batched
        SQLite transaction so large skill libraries scan quickly while preserving full SHA-256
        accuracy, modification detection, deletion detection, and cross-root divergence tracking.
        """
        agents_summary: List[Dict[str, Any]] = []
        discovered_skills = 0
        discovered_installations = 0
        cache_hits = 0
        cache_misses = 0
        removed_installations = 0
        removed_source_copies = 0
        errors: List[Dict[str, str]] = []

        with self.repo.db.batch_transaction():
            scan_cache = self.repo.get_scan_cache_map() if use_incremental_cache else {}

            # Fast lookup sets of existing skills, versions, and installations for safe cache validation
            with self.repo.db.transaction() as conn:
                existing_versions = {
                    (r["skill_id"], r["sha256"])
                    for r in conn.execute("SELECT skill_id, sha256 FROM skill_versions").fetchall()
                }
                existing_install_sha = {
                    (r["agent_id"], r["destination_path"]): (r["installed_sha256"], r["ownership"], r["status"])
                    for r in conn.execute(
                        "SELECT agent_id, destination_path, installed_sha256, ownership, status FROM installations"
                    ).fetchall()
                }
                existing_copy_sha = {
                    r["copy_path"]: (r["sha256"], r["status"])
                    for r in conn.execute("SELECT copy_path, sha256, status FROM source_copies").fetchall()
                }

            # 1. Detect all registered agent adapters and single-pass scan their installations
            for agent_id, adapter in self.adapters.items():
                try:
                    agent_rec = adapter.detect()
                    self.repo.upsert_agent(agent_rec)
                    root = adapter.root_path()
                    root_str = str(root)
                    observed_dest_paths: set[str] = set()
                    observed_cache_keys: set[str] = set()
                    found_in_agent = 0

                    if root.exists() and root.is_dir():
                        src_rec = self.repo.upsert_source(
                            SourceRecord(
                                source_id="",
                                source_type="local",
                                name=f"local:{root.name}",
                                location=root_str,
                            )
                        )
                        try:
                            entries = sorted(root.iterdir(), key=lambda p: p.name.lower())
                        except OSError as exc:
                            errors.append({"source": f"agent:{agent_id}", "path": root_str, "error": str(exc)})
                            entries = []

                        for entry in entries:
                            if is_excluded_skill_name(entry.name) or not entry.is_dir():
                                continue
                            if not (entry / "SKILL.md").is_file():
                                continue
                            dest_str = str(entry)
                            path_key = os.path.normcase(dest_str)
                            observed_dest_paths.add(dest_str)
                            observed_cache_keys.add(path_key)
                            is_link = is_symlink_or_junction(entry)

                            try:
                                fp = compute_directory_fingerprint(entry)
                                cached = scan_cache.get(path_key) if use_incremental_cache else None
                                marker = read_managed_marker(entry)
                                ownership = "unmanaged"
                                marker_ver: Optional[str] = None
                                if marker and marker.get("managed_by") == "forge-skill-intelligence":
                                    raw_own = str(marker.get("ownership", "managed"))
                                    ownership = raw_own if raw_own in {"managed", "adopted"} else "managed"
                                    marker_ver = marker.get("declared_version")

                                cache_valid = bool(
                                    cached
                                    and cached["fingerprint"] == fp
                                    and (cached["skill_id"], cached["sha256"]) in existing_versions
                                    and not materialize_vault
                                    and not run_security_scan
                                )

                                if cache_valid:
                                    cache_hits += 1
                                    resolved_id = cached["skill_id"]
                                    sha256 = cached["sha256"]
                                    declared_ver = marker_ver or cached["declared_version"]
                                    prev_inst = existing_install_sha.get((agent_id, dest_str))
                                    if (
                                        prev_inst is None
                                        or prev_inst[0] != sha256
                                        or prev_inst[1] != ownership
                                        or prev_inst[2] == "removed"
                                    ):
                                        verified = bool(marker and marker.get("version_sha256") == sha256)
                                        self.repo.upsert_installation(
                                            InstallationRecord(
                                                installation_id=f"inst_{agent_id}_{resolved_id}",
                                                skill_id=resolved_id,
                                                agent_id=agent_id,
                                                destination_path=dest_str,
                                                ownership=ownership,
                                                installed_version=declared_ver,
                                                installed_sha256=sha256,
                                                is_symlink=is_link,
                                                verified=verified,
                                                status="installed",
                                            )
                                        )
                                        existing_install_sha[(agent_id, dest_str)] = (sha256, ownership, "installed")
                                    prev_copy = existing_copy_sha.get(dest_str)
                                    if prev_copy is None or prev_copy[0] != sha256 or prev_copy[1] == "removed":
                                        self.repo.upsert_source_copy(
                                            skill_id=resolved_id,
                                            source_location=root_str,
                                            copy_path=dest_str,
                                            sha256=sha256,
                                            agent_id=agent_id,
                                            ownership=ownership,
                                            is_symlink=is_link,
                                            status="active",
                                        )
                                        existing_copy_sha[dest_str] = (sha256, "active")
                                else:
                                    cache_misses += 1
                                    digest = compute_package_digest(entry)
                                    sha256, fcount, tbytes, scripts = digest
                                    skill, version, _ = self.distributor.ingest_directory(
                                        entry,
                                        skill_id=entry.name.lower(),
                                        source_type="local",
                                        source_location=root_str,
                                        materialize=materialize_vault,
                                        run_security_scan=run_security_scan,
                                        actor=actor,
                                        precomputed_digest=digest,
                                        source_id_override=src_rec.source_id,
                                    )
                                    resolved_id = skill.skill_id
                                    existing_versions.add((resolved_id, version.sha256))
                                    declared_ver = marker_ver or version.declared_version
                                    verified = bool(marker and marker.get("version_sha256") == version.sha256)
                                    self.repo.upsert_installation(
                                        InstallationRecord(
                                            installation_id=f"inst_{agent_id}_{resolved_id}",
                                            skill_id=resolved_id,
                                            agent_id=agent_id,
                                            destination_path=dest_str,
                                            ownership=ownership,
                                            installed_version=declared_ver,
                                            installed_sha256=version.sha256,
                                            is_symlink=is_link,
                                            verified=verified,
                                            status="installed",
                                        )
                                    )
                                    existing_install_sha[(agent_id, dest_str)] = (version.sha256, ownership, "installed")
                                    self.repo.upsert_source_copy(
                                        skill_id=resolved_id,
                                        source_location=root_str,
                                        copy_path=dest_str,
                                        sha256=version.sha256,
                                        agent_id=agent_id,
                                        ownership=ownership,
                                        is_symlink=is_link,
                                        status="active",
                                    )
                                    existing_copy_sha[dest_str] = (version.sha256, "active")
                                    self.repo.upsert_scan_cache(
                                        path_key=path_key,
                                        root_location=root_str,
                                        agent_id=agent_id,
                                        skill_id=resolved_id,
                                        fingerprint=fp,
                                        sha256=version.sha256,
                                        file_count=fcount,
                                        total_bytes=tbytes,
                                        has_scripts=bool(scripts),
                                        declared_version=declared_ver,
                                    )

                                found_in_agent += 1
                                discovered_installations += 1
                            except Exception as exc:
                                errors.append(
                                    {
                                        "source": f"agent:{agent_id}",
                                        "path": dest_str,
                                        "error": str(exc),
                                    }
                                )

                    # Mark deleted installations & source copies for this agent root and evict stale cache
                    removed_installations += self.repo.mark_missing_installations_removed(
                        agent_id, observed_dest_paths
                    )
                    removed_source_copies += self.repo.mark_missing_source_copies_removed(
                        root_str, observed_dest_paths
                    )
                    self.repo.evict_scan_cache_for_root(root_str, observed_cache_keys)

                    agents_summary.append(
                        {
                            "agent_id": agent_id,
                            "display_name": agent_rec.display_name,
                            "detected": agent_rec.detected,
                            "root_path": agent_rec.root_path,
                            "installations_found": found_in_agent,
                        }
                    )
                except Exception as exc:
                    errors.append({"source": f"agent:{agent_id}", "path": "", "error": str(exc)})

            # 2. Scan extra user/repo local skill roots (e.g., ~/.agents/skills, repo .agents/skills)
            roots_to_scan: List[Path] = list(self.config.extra_local_roots)
            if extra_roots:
                roots_to_scan.extend(Path(p) for p in extra_roots)

            seen_roots: set[str] = {
                os.path.normcase(str(adapter.root_path())) for adapter in self.adapters.values()
            }
            extra_roots_count = 0
            for raw_root in roots_to_scan:
                root = raw_root.expanduser().resolve()
                key = os.path.normcase(str(root))
                if key in seen_roots or not root.is_dir():
                    continue
                seen_roots.add(key)
                extra_roots_count += 1
                root_str = str(root)
                src_rec = self.repo.upsert_source(
                    SourceRecord(
                        source_id="",
                        source_type="local",
                        name=f"local:{root.name}",
                        location=root_str,
                    )
                )
                observed_copy_paths: set[str] = set()
                observed_cache_keys_extra: set[str] = set()
                try:
                    children = sorted(root.iterdir(), key=lambda p: p.name.lower())
                except OSError as exc:
                    errors.append({"source": "local_root", "path": root_str, "error": str(exc)})
                    continue
                for entry in children:
                    if not entry.is_dir() or is_excluded_skill_name(entry.name):
                        continue
                    if not (entry / "SKILL.md").is_file():
                        continue
                    entry_str = str(entry)
                    path_key = os.path.normcase(entry_str)
                    observed_copy_paths.add(entry_str)
                    observed_cache_keys_extra.add(path_key)
                    is_link = is_symlink_or_junction(entry)

                    try:
                        fp = compute_directory_fingerprint(entry)
                        cached = scan_cache.get(path_key) if use_incremental_cache else None
                        cache_valid = bool(
                            cached
                            and cached["fingerprint"] == fp
                            and (cached["skill_id"], cached["sha256"]) in existing_versions
                            and not materialize_vault
                            and not run_security_scan
                        )
                        if cache_valid:
                            cache_hits += 1
                            resolved_id = cached["skill_id"]
                            sha256 = cached["sha256"]
                            prev_copy = existing_copy_sha.get(entry_str)
                            if prev_copy is None or prev_copy[0] != sha256 or prev_copy[1] == "removed":
                                self.repo.upsert_source_copy(
                                    skill_id=resolved_id,
                                    source_location=root_str,
                                    copy_path=entry_str,
                                    sha256=sha256,
                                    agent_id=None,
                                    ownership="unmanaged",
                                    is_symlink=is_link,
                                    status="active",
                                )
                                existing_copy_sha[entry_str] = (sha256, "active")
                        else:
                            cache_misses += 1
                            digest = compute_package_digest(entry)
                            sha256, fcount, tbytes, scripts = digest
                            skill, version, _ = self.distributor.ingest_directory(
                                entry,
                                skill_id=entry.name,
                                source_type="local",
                                source_location=root_str,
                                materialize=materialize_vault,
                                run_security_scan=run_security_scan,
                                actor=actor,
                                precomputed_digest=digest,
                                source_id_override=src_rec.source_id,
                            )
                            resolved_id = skill.skill_id
                            existing_versions.add((resolved_id, version.sha256))
                            self.repo.upsert_source_copy(
                                skill_id=resolved_id,
                                source_location=root_str,
                                copy_path=entry_str,
                                sha256=version.sha256,
                                agent_id=None,
                                ownership="unmanaged",
                                is_symlink=is_link,
                                status="active",
                            )
                            existing_copy_sha[entry_str] = (version.sha256, "active")
                            self.repo.upsert_scan_cache(
                                path_key=path_key,
                                root_location=root_str,
                                agent_id=None,
                                skill_id=resolved_id,
                                fingerprint=fp,
                                sha256=version.sha256,
                                file_count=fcount,
                                total_bytes=tbytes,
                                has_scripts=bool(scripts),
                                declared_version=version.declared_version,
                            )
                        discovered_skills += 1
                    except Exception as exc:
                        errors.append(
                            {"source": "local_root", "path": entry_str, "error": str(exc)}
                        )

                removed_source_copies += self.repo.mark_missing_source_copies_removed(
                    root_str, observed_copy_paths
                )
                self.repo.evict_scan_cache_for_root(root_str, observed_cache_keys_extra)

            duplicates = self.repo.detect_duplicates_and_divergence()
            self.repo.log_operation(
                operation="discover_local",
                actor=actor,
                status="success" if not errors else "partial",
                summary=(
                    f"Scanned {len(self.adapters)} agents and {extra_roots_count} extra root(s): "
                    f"{discovered_installations} installation(s), {duplicates['agent_divergent_count']} agent-divergent, "
                    f"{duplicates['cross_root_divergent_count']} cross-root-divergent "
                    f"(cache hits={cache_hits}, misses={cache_misses})."
                ),
                details={
                    "errors_count": len(errors),
                    "cache_hits": cache_hits,
                    "cache_misses": cache_misses,
                    "removed_installations": removed_installations,
                    "removed_source_copies": removed_source_copies,
                },
            )

        return {
            "agents": agents_summary,
            "extra_roots_scanned": extra_roots_count,
            "installations_indexed": discovered_installations,
            "extra_skills_indexed": discovered_skills,
            "cache_hits": cache_hits,
            "cache_misses": cache_misses,
            "removed_installations": removed_installations,
            "removed_source_copies": removed_source_copies,
            "duplicates": {
                "duplicated_count": duplicates["duplicated_count"],
                "divergent_count": duplicates["divergent_count"],
                "agent_divergent_count": duplicates["agent_divergent_count"],
                "cross_root_duplicated_count": duplicates["cross_root_duplicated_count"],
                "cross_root_divergent_count": duplicates["cross_root_divergent_count"],
                "multi_version_skills_count": duplicates["multi_version_skills_count"],
                "source_root_copies_count": duplicates["source_root_copies_count"],
            },
            "errors": errors,
        }


class GitRepoDiscovery:
    """Safely inspect local or remote Git repositories for SKILL.md packages without executing scripts."""

    def __init__(self, config: SkillIntelConfig, distributor: DistributionManager):
        self.config = config
        self.distributor = distributor

    def _run_git(self, args: Sequence[str], *, cwd: Optional[Path] = None) -> Tuple[int, str, str]:
        env = os.environ.copy()
        env["GIT_TERMINAL_PROMPT"] = "0"
        try:
            proc = subprocess.run(
                ["git", "-c", "core.hooksPath=/dev/null", *args],
                cwd=str(cwd) if cwd else None,
                capture_output=True,
                text=True,
                timeout=self.config.network_timeout_seconds,
                env=env,
            )
            return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
        except FileNotFoundError:
            return 127, "", "git executable is not available on PATH."
        except subprocess.TimeoutExpired:
            return 124, "", f"git command timed out after {self.config.network_timeout_seconds}s."

    def discover_repository(
        self,
        repo_location: str,
        *,
        materialize: bool = True,
        run_security_scan: bool = True,
        actor: str = "discovery",
    ) -> Dict[str, Any]:
        """Inspect a local git directory or clone a remote HTTPS/SSH repo shallowly into cache."""
        loc = repo_location.strip()
        is_local = Path(loc).expanduser().is_dir()
        checkout_dir: Path
        if is_local:
            checkout_dir = Path(loc).expanduser().resolve()
        else:
            if not (loc.startswith("https://") or loc.startswith("http://") or loc.startswith("git@")):
                raise ValueError("Remote Git source must start with https://, http://, or git@.")
            self.config.ensure_directories()
            cache_key = hashlib.sha256(loc.encode("utf-8")).hexdigest()[:16]
            checkout_dir = self.config.cache_dir / "git" / cache_key
            if checkout_dir.exists():
                code, _, err = self._run_git(["pull", "--ff-only"], cwd=checkout_dir)
                if code != 0:
                    shutil.rmtree(checkout_dir, ignore_errors=True)
            if not checkout_dir.exists():
                checkout_dir.parent.mkdir(parents=True, exist_ok=True)
                code, _, err = self._run_git(
                    ["clone", "--depth", "1", "--no-recurse-submodules", loc, str(checkout_dir)]
                )
                if code != 0:
                    raise RuntimeError(f"Git clone failed: {err}")

        code, commit_sha, _ = self._run_git(["rev-parse", "HEAD"], cwd=checkout_dir)
        resolved_commit = commit_sha if code == 0 and commit_sha else None

        found_dirs: List[Path] = []
        for root, dirs, files in os.walk(checkout_dir, followlinks=False):
            dirs[:] = [d for d in sorted(dirs) if d not in {".git", "node_modules", "__pycache__", "venv", ".venv"}]
            if "SKILL.md" in files:
                p = Path(root)
                if not is_excluded_skill_name(p.name):
                    found_dirs.append(p)
                dirs[:] = []  # Do not recurse inside a skill directory

        ingested: List[Dict[str, Any]] = []
        errors: List[Dict[str, str]] = []
        for sdir in found_dirs:
            try:
                skill, ver, rev = self.distributor.ingest_directory(
                    sdir,
                    skill_id=sdir.name,
                    source_type="git",
                    source_location=loc,
                    source_commit=resolved_commit,
                    materialize=materialize,
                    run_security_scan=run_security_scan,
                    actor=actor,
                )
                ingested.append(
                    {
                        "skill_id": skill.skill_id,
                        "name": skill.name,
                        "sha256": ver.sha256,
                        "source_commit": resolved_commit,
                        "severity": rev.severity if rev else "unscanned",
                    }
                )
            except Exception as exc:
                errors.append({"path": str(sdir), "error": str(exc)})

        return {
            "source_type": "git",
            "location": loc,
            "commit": resolved_commit,
            "skills_ingested": ingested,
            "errors": errors,
        }


class SkillsShDiscovery:
    """Bounded, cached adapter for discovering community skills via `npx skills find`."""

    def __init__(self, config: SkillIntelConfig):
        self.config = config

    def _cache_file(self, query: str) -> Path:
        key = hashlib.sha256(query.strip().lower().encode("utf-8")).hexdigest()[:16]
        return self.config.cache_dir / "skills_sh" / f"{key}.json"

    def search(self, query: str, *, use_cache: bool = True) -> Dict[str, Any]:
        cleaned = (query or "").strip()
        if not cleaned:
            return {"source": "skills_sh", "query": "", "cached": False, "results": [], "error": None}

        self.config.ensure_directories()
        cfile = self._cache_file(cleaned)
        if use_cache and cfile.is_file():
            try:
                payload = json.loads(cfile.read_text(encoding="utf-8"))
                age = time.time() - float(payload.get("cached_at_epoch", 0))
                if age <= self.config.discovery_cache_ttl_seconds:
                    return {
                        "source": "skills_sh",
                        "query": cleaned,
                        "cached": True,
                        "results": payload.get("results", []),
                        "error": None,
                    }
            except (OSError, json.JSONDecodeError, ValueError):
                pass

        npx_bin = shutil.which("npx") or shutil.which("npx.cmd")
        if not npx_bin:
            return {
                "source": "skills_sh",
                "query": cleaned,
                "cached": False,
                "results": [],
                "error": "npx CLI not available on PATH; skipping remote skills.sh lookup.",
            }

        last_err: Optional[str] = None
        for _ in range(max(1, self.config.network_max_retries)):
            try:
                proc = subprocess.run(
                    [npx_bin, "--yes", "skills", "find", cleaned],
                    capture_output=True,
                    text=True,
                    timeout=self.config.network_timeout_seconds,
                )
                output = _strip_ansi(proc.stdout + "\n" + proc.stderr)
                parsed = self._parse_cli_output(output)
                if proc.returncode == 0 or parsed:
                    cfile.parent.mkdir(parents=True, exist_ok=True)
                    cfile.write_text(
                        json.dumps(
                            {
                                "query": cleaned,
                                "cached_at_epoch": time.time(),
                                "cached_at": utc_now_iso(),
                                "results": parsed,
                            },
                            indent=2,
                        ),
                        encoding="utf-8",
                    )
                    return {
                        "source": "skills_sh",
                        "query": cleaned,
                        "cached": False,
                        "results": parsed,
                        "error": None,
                    }
                last_err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()[:240]
            except subprocess.TimeoutExpired:
                last_err = f"skills.sh search timed out after {self.config.network_timeout_seconds}s."
            except OSError as exc:
                last_err = str(exc)

        return {
            "source": "skills_sh",
            "query": cleaned,
            "cached": False,
            "results": [],
            "error": last_err or "Remote skills.sh search unavailable.",
        }

    @staticmethod
    def _parse_cli_output(raw_output: str) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        seen: set[str] = set()
        lines = [line.strip() for line in raw_output.splitlines() if line.strip()]
        for idx, line in enumerate(lines):
            match = SKILLS_SH_LINE_RE.search(line)
            if not match:
                continue
            ref = match.group(1)
            if ref in seen:
                continue
            seen.add(ref)
            repo_part, skill_part = ref.split("@", 1)
            skill_id = slugify_skill_id(skill_part)
            url = f"https://skills.sh/{repo_part}/{skill_part}"
            # Check next line for an explicit https://skills.sh/... URL if printed by CLI
            if idx + 1 < len(lines) and "https://skills.sh/" in lines[idx + 1]:
                u_match = re.search(r"https://skills\.sh/\S+", lines[idx + 1])
                if u_match:
                    url = u_match.group(0)
            installs_match = re.search(r"(\d[\d.,]*[KkMm]?)\s+installs?", line)
            results.append(
                {
                    "skill_id": skill_id or skill_part.lower(),
                    "name": skill_part,
                    "package_ref": ref,
                    "repository": f"https://github.com/{repo_part}",
                    "source_type": "skills_sh",
                    "source_location": url,
                    "installs_hint": installs_match.group(1) if installs_match else "unknown",
                    "trust_status": "unreviewed",
                    "installed_locally": False,
                }
            )
        return results[:50]


class DiscoveryService:
    """Aggregates local registry/filesystem discovery with remote skills.sh and Git inspection."""

    def __init__(
        self,
        config: SkillIntelConfig,
        repo: SkillRepository,
        distributor: DistributionManager,
        adapters: Dict[str, SkillAdapter],
    ):
        self.config = config
        self.repo = repo
        self.local = LocalRootDiscovery(config, repo, distributor, adapters)
        self.git = GitRepoDiscovery(config, distributor)
        self.skills_sh = SkillsShDiscovery(config)

    def search(
        self,
        query: str,
        *,
        sources: Sequence[str] = ("local", "skills_sh"),
        use_cache: bool = True,
    ) -> Dict[str, Any]:
        cleaned = (query or "").strip()
        combined: List[Dict[str, Any]] = []
        source_status: Dict[str, Any] = {}
        local_ids: set[str] = set()

        if "local" in sources:
            local_matches = self.repo.list_skills(search=cleaned or None, limit=100)
            for s in local_matches:
                local_ids.add(s.skill_id)
                installs = self.repo.list_installations(skill_id=s.skill_id)
                combined.append(
                    {
                        "skill_id": s.skill_id,
                        "name": s.name,
                        "description": s.description,
                        "category": s.category,
                        "source_type": s.source_type,
                        "source_location": s.source_location,
                        "latest_version": s.latest_version,
                        "latest_sha256": s.latest_sha256,
                        "trust_status": s.trust_status,
                        "license": s.license,
                        "installed_locally": len(installs) > 0,
                        "installed_agents": sorted({i.agent_id for i in installs}),
                        "package_ref": None,
                    }
                )
            source_status["local"] = {"ok": True, "count": len(local_matches), "error": None}

        if "skills_sh" in sources and cleaned:
            remote = self.skills_sh.search(cleaned, use_cache=use_cache)
            source_status["skills_sh"] = {
                "ok": remote["error"] is None,
                "cached": remote["cached"],
                "count": len(remote["results"]),
                "error": remote["error"],
            }
            for item in remote["results"]:
                if item["skill_id"] in local_ids:
                    item["installed_locally"] = True
                combined.append(item)

        return {
            "query": cleaned,
            "total": len(combined),
            "results": combined,
            "sources": source_status,
        }
