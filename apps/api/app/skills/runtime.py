"""Safe, progressive skill discovery and loading for Forge runs."""
from __future__ import annotations

import hashlib
import logging
import os
import re
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)
MAX_SKILLS = 1000
MAX_METADATA_BYTES = 32 * 1024
MAX_SKILL_BYTES = 32 * 1024
MAX_TOTAL_SKILL_BYTES = 48 * 1024
MAX_REFERENCE_BYTES = 12 * 1024
MAX_TOTAL_REFERENCE_BYTES = 24 * 1024
MAX_REFERENCES_PER_SKILL = 3
MAX_ACTIVE_SKILLS = 4
_DISCOVERY_CACHE_TTL_SECONDS = 15.0
_DISCOVERY_CACHE: dict[tuple, tuple[float, list[dict[str, Any]]]] = {}
_SKILL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,79}$")
_FRONTMATTER_RE = re.compile(r"\A---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|$)", re.DOTALL)
_VERSION_RE = re.compile(r"^\s*version:\s*[\"']?([^\"'\s]+)", re.MULTILINE)
_TRIGGER_RE = re.compile(r"""["“]([^"”]{2,80})["”]""")
_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9+.#-]{1,40}", re.IGNORECASE)
_REFERENCE_LINK_RE = re.compile(r"\[([^\]]{1,160})\]\(([A-Za-z0-9._/-]{1,240}\.md)\)", re.IGNORECASE)
_REFERENCE_CODE_RE = re.compile(r"`([A-Za-z0-9._/-]{1,240}\.md)`", re.IGNORECASE)
_HIGH_SIGNAL = {"ui", "ux", "design", "frontend", "front-end", "ios", "sprint", "habit", "engagement", "usability", "heuristic", "accessibility", "visual", "interface", "layout", "typography", "retention", "security", "llm", "rag", "prompt", "injection", "testing", "playwright", "react", "performance", "database", "backend", "fastapi", "python", "sql", "api"}


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[4]


def _configured_roots(project_root: str | None = None, user_id: str | None = None) -> list[tuple[Path, str]]:
    roots: list[tuple[Path, str]] = []
    if project_root:
        try:
            project_base = Path(project_root).expanduser().resolve()
            candidate = project_base / ".agents" / "skills"
            resolved_candidate = candidate.resolve()
            if _inside(resolved_candidate, project_base):
                roots.append((resolved_candidate, "project"))
        except (OSError, RuntimeError):
            logger.warning("Could not resolve project skill root safely")
    roots.append((_repo_root() / ".agents" / "skills", "forge"))
    user_home = Path.home()
    roots.append((user_home / ".agents" / "skills", "user"))
    roots.append((user_home / ".claude" / "skills", "claude"))
    roots.append((user_home / ".gemini" / "config" / "skills", "gemini"))
    # Gemini CLI's native global skill directory is distinct from Antigravity's config directory.
    roots.append((user_home / ".gemini" / "skills", "gemini_cli"))
    if user_id and re.fullmatch(r"[0-9a-fA-F-]{36}", str(user_id)):
        roots.append((user_home / ".forge" / "skills" / str(user_id), "user_import"))
    for raw in os.environ.get("FORGE_SKILL_ROOTS", "").split(os.pathsep):
        if raw.strip():
            roots.append((Path(raw.strip()), "configured"))
    unique: list[tuple[Path, str]] = []
    seen: set[str] = set()
    for root, source in roots:
        try:
            resolved = root.expanduser().resolve()
        except (OSError, RuntimeError):
            continue
        key = os.path.normcase(str(resolved))
        if key not in seen:
            seen.add(key)
            unique.append((resolved, source))
    return unique


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (OSError, ValueError, RuntimeError):
        return False


def _parse_frontmatter(raw: str) -> dict[str, str] | None:
    match = _FRONTMATTER_RE.match(raw)
    if not match:
        return None
    header = match.group(1)
    fields: dict[str, str] = {}
    for field in ("name", "description", "license"):
        found = re.search(rf"^{field}:\s*(.*?)\s*$", header, re.MULTILINE)
        if not found:
            continue
        value = found.group(1).strip()
        if value in {">", ">-", ">+", "|", "|-", "|+"}:  # YAML block text: the indented lines below
            block = []
            for line in header[found.end():].lstrip("\r\n").splitlines():
                if line and not line[0].isspace():
                    break
                block.append(line.strip())
            value = " ".join(filter(None, block))[:3000]
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            quote = value[0]
            value = value[1:-1]
            if quote == "'":
                value = value.replace("''", "'")
        fields[field] = value
    version = _VERSION_RE.search(header)
    if version:
        fields["version"] = version.group(1)
    if not fields.get("name") or not fields.get("description"):
        return None
    return fields


def _root_signature(roots: list[tuple[Path, str]]) -> tuple:
    """Invalidate metadata when a package or its SKILL.md changes, not only the root."""
    signature = []
    for root, _source in roots:
        try:
            root_stat = root.stat()
            package_signatures = []
            for directory in sorted(root.iterdir(), key=lambda item: item.name.lower())[:MAX_SKILLS]:
                try:
                    if not directory.is_dir() or not _inside(directory, root):
                        continue
                    entrypoint = directory / "SKILL.md"
                    stat = entrypoint.stat() if entrypoint.is_file() and _inside(entrypoint, directory) else None
                    package_signatures.append((directory.name, directory.stat().st_mtime_ns, stat.st_mtime_ns if stat else 0, stat.st_size if stat else 0))
                except OSError:
                    continue
            signature.append((str(root), root_stat.st_mtime_ns, tuple(package_signatures)))
        except OSError:
            signature.append((str(root), 0, ()))
    return tuple(signature)


def discover_skills(project_root: str | None = None, user_id: str | None = None) -> list[dict[str, Any]]:
    """Discover metadata only; do not load skill instruction bodies."""
    roots = _configured_roots(project_root, user_id)
    root_signature = _root_signature(roots)
    now = time.monotonic()
    cached = _DISCOVERY_CACHE.get(root_signature)
    if cached and now - cached[0] < _DISCOVERY_CACHE_TTL_SECONDS:
        return [dict(item) for item in cached[1]]

    found: dict[str, dict[str, Any]] = {}
    for root, source in roots:
        if not root.is_dir():
            continue
        try:
            entries = sorted(root.iterdir(), key=lambda p: p.name.lower())
        except OSError as exc:
            logger.warning("Could not enumerate skill root %s: %s", root, exc)
            continue
        for directory in entries:
            if len(found) >= MAX_SKILLS:
                return sorted(found.values(), key=lambda item: item["skill_id"])
            skill_id = directory.name
            if not _SKILL_ID_RE.fullmatch(skill_id) or skill_id in found:
                continue
            try:
                if not directory.is_dir() or not _inside(directory, root):
                    continue
                entrypoint = directory / "SKILL.md"
                if not entrypoint.is_file() or not _inside(entrypoint, directory):
                    continue
                if entrypoint.stat().st_size > MAX_METADATA_BYTES:
                    continue
                raw = entrypoint.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                continue
            metadata = _parse_frontmatter(raw)
            if not metadata:
                continue
            name = metadata["name"].strip()
            description = metadata["description"].strip()
            if not name or len(name) > 100 or not description or len(description) > 3000:
                continue
            found[skill_id] = {
                "skill_id": skill_id,
                "name": name,
                "description": description,
                "version": metadata.get("version"),
                "license": metadata.get("license"),
                "source": source,
                "trust_status": "untrusted",
                "sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
            }
    result = sorted(found.values(), key=lambda item: item["skill_id"])
    if len(_DISCOVERY_CACHE) > 64:
        _DISCOVERY_CACHE.clear()
    _DISCOVERY_CACHE[root_signature] = (now, [dict(item) for item in result])
    return result


def enabled_skill_ids(project_settings: dict[str, Any] | None) -> list[str]:
    settings = project_settings if isinstance(project_settings, dict) else {}
    runtime = settings.get("skill_runtime")
    values = runtime.get("enabled_skill_ids") if isinstance(runtime, dict) else None
    if not isinstance(values, list):
        return []
    return list(dict.fromkeys(value for value in values if isinstance(value, str) and _SKILL_ID_RE.fullmatch(value)))


def _tokens(value: str) -> set[str]:
    return {token.lower() for token in _TOKEN_RE.findall(value or "")}


def _activation_score(skill: dict[str, Any], task: str) -> int:
    task_tokens = _tokens(task)
    if not task_tokens:
        return 0
    score = 0
    for phrase in _TRIGGER_RE.findall(skill["description"]):
        phrase_tokens = _tokens(phrase)
        if phrase_tokens and phrase_tokens.issubset(task_tokens):
            score = max(score, 10 + len(phrase_tokens))
    name_tokens = _tokens(skill["skill_id"].replace("-", " "))
    score = max(score, len(task_tokens & name_tokens) * 3)
    score = max(score, len(task_tokens & _tokens(skill["description"]) & _HIGH_SIGNAL) * 3)
    return score if score >= 3 else 0


def _read_skill_body(root: Path, skill_id: str) -> str | None:
    directory = root / skill_id
    try:
        resolved_dir = directory.resolve(strict=True)
        resolved_root = root.resolve(strict=True)
        if not resolved_dir.is_dir() or not _inside(resolved_dir, resolved_root):
            return None
        entrypoint = resolved_dir / "SKILL.md"
        if not entrypoint.is_file() or not _inside(entrypoint, resolved_dir):
            return None
        if entrypoint.stat().st_size > MAX_SKILL_BYTES:
            return None
        raw = entrypoint.read_text(encoding="utf-8")
    except (OSError, UnicodeError, RuntimeError):
        return None
    match = _FRONTMATTER_RE.match(raw)
    return raw[match.end():].strip() if match else None


def _load_relevant_references(skill_dir: Path, body: str, task: str, remaining_bytes: int) -> list[tuple[str, str]]:
    """Load a small set of task-relevant Markdown references linked by SKILL.md.

    Relative Markdown links may target nested rule/reference folders inside the
    selected package. Traversal, hidden paths, symlinks, non-Markdown files,
    deep paths, and oversized files are rejected.
    """
    task_tokens = _tokens(task)
    candidates: dict[str, tuple[int, str]] = {}
    for line in body.splitlines():
        linked = _REFERENCE_LINK_RE.findall(line)
        code_paths = [
            (Path(relative).stem.replace("-", " "), relative)
            for relative in _REFERENCE_CODE_RE.findall(line)
        ]
        for label, relative in [*linked, *code_paths]:
            path = Path(relative)
            if (
                path.is_absolute()
                or len(path.parts) < 2
                or len(path.parts) > 4
                or any(part in {".", ".."} or part.startswith(".") or ":" in part for part in path.parts)
                or path.suffix.lower() != ".md"
            ):
                continue
            score = len(task_tokens & _tokens(f"{label} {line}"))
            if score:
                previous = candidates.get(relative)
                if previous is None or score > previous[0]:
                    candidates[relative] = (score, label)
    loaded: list[tuple[str, str]] = []
    used = 0
    for relative, (score, label) in sorted(candidates.items(), key=lambda item: (-item[1][0], item[0].lower())):
        if len(loaded) >= MAX_REFERENCES_PER_SKILL or used >= min(MAX_TOTAL_REFERENCE_BYTES, remaining_bytes):
            break
        try:
            reference = (skill_dir / relative).resolve(strict=True)
            if not _inside(reference, skill_dir) or not reference.is_file() or reference.suffix.lower() != ".md":
                continue
            size = reference.stat().st_size
            if size <= 0 or size > MAX_REFERENCE_BYTES or used + size > min(MAX_TOTAL_REFERENCE_BYTES, remaining_bytes):
                continue
            content = reference.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError, RuntimeError):
            continue
        if not content:
            continue
        used += len(content.encode("utf-8"))
        loaded.append((relative, content))
    return loaded


def load_project_skills(project_settings: dict[str, Any] | None, task: str, project_root: str | None = None, user_id: str | None = None, global_enabled_ids: list[str] | None = None, blocked_skill_ids: list[str] | None = None) -> dict[str, Any]:
    """Load explicitly enabled, task-matched skills and only relevant safe references."""
    enabled = set(enabled_skill_ids(project_settings)) | {
        value for value in (global_enabled_ids or [])
        if isinstance(value, str) and _SKILL_ID_RE.fullmatch(value)
    }
    enabled.difference_update(value for value in (blocked_skill_ids or []) if isinstance(value, str))
    if not enabled:
        return {"skill_ids": [], "instructions": ""}
    roots = _configured_roots(project_root, user_id)
    catalog = discover_skills(project_root, user_id)
    root_by_skill: dict[str, Path] = {}
    for skill in catalog:
        skill_id = skill["skill_id"]
        if skill_id not in enabled:
            continue
        for root, source in roots:
            if source != skill["source"]:
                continue
            directory = root / skill_id
            entrypoint = directory / "SKILL.md"
            try:
                if (
                    not directory.is_dir()
                    or not _inside(directory, root)
                    or not entrypoint.is_file()
                    or not _inside(entrypoint, directory)
                    or entrypoint.stat().st_size > MAX_METADATA_BYTES
                ):
                    continue
                raw = entrypoint.read_text(encoding="utf-8")
            except (OSError, UnicodeError, RuntimeError):
                continue
            if hashlib.sha256(raw.encode("utf-8")).hexdigest() == skill["sha256"]:
                root_by_skill[skill_id] = root
                break
    candidates = []
    for skill in catalog:
        skill_id = skill["skill_id"]
        if skill_id in enabled and skill_id in root_by_skill:
            score = _activation_score(skill, task)
            if score:
                candidates.append((score, skill))
    candidates.sort(key=lambda item: (-item[0], item[1]["skill_id"]))
    sections: list[str] = []
    selected: list[str] = []
    total_bytes = 0
    total_reference_bytes = 0
    for _, skill in candidates[:MAX_ACTIVE_SKILLS]:
        body = _read_skill_body(root_by_skill[skill["skill_id"]], skill["skill_id"])
        if not body:
            continue
        size = len(body.encode("utf-8"))
        if total_bytes + size > MAX_TOTAL_SKILL_BYTES:
            continue
        total_bytes += size
        reference_sections = []
        references = _load_relevant_references(
            root_by_skill[skill["skill_id"]] / skill["skill_id"],
            body,
            task,
            min(MAX_TOTAL_SKILL_BYTES - total_bytes, MAX_TOTAL_REFERENCE_BYTES - total_reference_bytes),
        )
        for relative, content in references:
            reference_size = len(content.encode("utf-8"))
            if total_bytes + reference_size > MAX_TOTAL_SKILL_BYTES:
                break
            total_bytes += reference_size
            total_reference_bytes += reference_size
            reference_sections.append(f"#### Reference: {relative}\n{content}")
        selected.append(skill["skill_id"])
        skill_section = (
            f"### {skill['name']} ({skill['skill_id']}, version {skill.get('version') or 'unspecified'})\n"
            f"Description: {skill['description']}\n\n{body}"
        )
        if reference_sections:
            skill_section += "\n\n" + "\n\n".join(reference_sections)
        sections.append(skill_section)
    return {"skill_ids": selected, "instructions": "\n\n---\n\n".join(sections)}
