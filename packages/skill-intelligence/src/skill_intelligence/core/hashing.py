"""Deterministic content hashing, frontmatter parsing, and path safety helpers."""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


MANAGED_MARKER_FILE = ".forge-skill-managed.json"
SKILL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,79}$")
FRONTMATTER_RE = re.compile(r"\A---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|$)", re.DOTALL)
SCRIPT_EXTENSIONS = {".py", ".sh", ".ps1", ".bat", ".cmd", ".js", ".mjs", ".cjs", ".ts", ".rb", ".pl"}

CATEGORY_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "frontend": ("react", "next", "nextjs", "frontend", "css", "tailwind", "html", "ui", "ux", "design", "webgl", "three", "gsap"),
    "backend": ("fastapi", "python", "django", "flask", "express", "node", "backend", "api", "graphql", "rest"),
    "database": ("sql", "postgres", "postgresql", "sqlite", "supabase", "neon", "drizzle", "prisma", "database", "migration"),
    "security": ("security", "auth", "oauth", "xss", "csrf", "injection", "owasp", "audit", "llm-security", "vulnerability"),
    "testing": ("playwright", "jest", "vitest", "pytest", "e2e", "testing", "qa", "browser", "a11y", "accessibility"),
    "agentic": ("agent", "mcp", "langgraph", "workflow", "orchestrat", "skill", "prompt", "rag", "llm", "ai-sdk"),
    "devops": ("docker", "vercel", "cloudflare", "netlify", "ci", "cd", "deploy", "kubernetes", "firebase"),
    "design": ("figma", "canva", "design-sprint", "refactoring-ui", "heuristic", "ios-hig", "typography", "motion"),
}


def is_valid_skill_id(skill_id: str) -> bool:
    return bool(skill_id and SKILL_ID_RE.fullmatch(skill_id))


def slugify_skill_id(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9._-]+", "-", (raw or "").strip().lower()).strip(".-_")
    cleaned = cleaned[:80]
    return cleaned if is_valid_skill_id(cleaned) else ""


def is_symlink_or_junction(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
        if hasattr(os.path, "isjunction") and os.path.isjunction(path):
            return True
    except OSError:
        return False
    return False


def is_path_within(path: Path, root: Path) -> bool:
    try:
        resolved_path = path.resolve()
        resolved_root = root.resolve()
        return os.path.normcase(os.path.commonpath([str(resolved_root), str(resolved_path)])) == os.path.normcase(str(resolved_root))
    except (OSError, ValueError, RuntimeError):
        return False


def parse_skill_frontmatter(raw_text: str) -> Dict[str, Any]:
    """Parse YAML-style frontmatter from SKILL.md without external YAML deps."""
    match = FRONTMATTER_RE.match(raw_text or "")
    if not match:
        return {}
    header = match.group(1)
    fields: Dict[str, Any] = {}
    current_key: Optional[str] = None
    for line in header.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if re.match(r"^\s+-\s+", line) and current_key:
            item = re.sub(r"^\s+-\s+", "", line).strip().strip('"').strip("'")
            existing = fields.get(current_key)
            if isinstance(existing, list):
                existing.append(item)
            else:
                fields[current_key] = [item]
            continue
        if ":" in line and not line.startswith(" "):
            k, v = line.split(":", 1)
            key = k.strip().lower()
            val = v.strip()
            current_key = key
            if not val:
                continue
            if len(val) >= 2 and val[0] == val[-1] and val[0] in {"'", '"'}:
                val = val[1:-1]
            elif val.startswith("[") and val.endswith("]"):
                parts = [p.strip().strip('"').strip("'") for p in val[1:-1].split(",") if p.strip()]
                fields[key] = parts
                continue
            fields[key] = val
    return fields


def infer_category(skill_id: str, name: str, description: str, declared_category: Optional[str] = None) -> str:
    if declared_category and declared_category.strip():
        return declared_category.strip().lower()[:40]
    haystack = f"{skill_id} {name} {description}".lower()
    best_cat = "general"
    best_hits = 0
    for cat, kws in CATEGORY_KEYWORDS.items():
        hits = sum(1 for kw in kws if kw in haystack)
        if hits > best_hits:
            best_hits = hits
            best_cat = cat
    return best_cat


DEFAULT_HASH_MAX_FILES = 2000


def compute_package_digest(
    package_dir: Path,
    *,
    exclude_marker: bool = True,
    max_files: int = DEFAULT_HASH_MAX_FILES,
) -> Tuple[str, int, int, List[str]]:
    """Compute a deterministic SHA-256 over relative paths and file contents.

    Returns ``(sha256_hex, file_count, total_bytes, script_paths)``.
    Does not follow symlinks; skips files escaping ``package_dir``.
    """
    hasher = hashlib.sha256()
    file_count = 0
    total_bytes = 0
    scripts: List[str] = []

    resolved_root = package_dir.resolve()
    entries: List[Tuple[str, Path]] = []

    for root, dirs, files in os.walk(resolved_root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__" and d != ".git")
        files.sort()
        for fname in files:
            if exclude_marker and fname == MANAGED_MARKER_FILE:
                continue
            fpath = Path(root) / fname
            if is_symlink_or_junction(fpath) and not is_path_within(fpath, resolved_root):
                continue
            try:
                rel = str(fpath.relative_to(resolved_root)).replace("\\", "/")
            except ValueError:
                continue
            entries.append((rel, fpath))
            if len(entries) >= max_files:
                break
        if len(entries) >= max_files:
            break

    entries.sort(key=lambda item: item[0])
    for rel, fpath in entries:
        if fpath.suffix.lower() in SCRIPT_EXTENSIONS:
            scripts.append(rel)
        try:
            data = fpath.read_bytes()
        except OSError:
            continue
        hasher.update(rel.encode("utf-8") + b"\x00")
        hasher.update(data)
        file_count += 1
        total_bytes += len(data)

    return hasher.hexdigest(), file_count, total_bytes, scripts


def compute_file_sha256(file_path: Path) -> Optional[str]:
    try:
        return hashlib.sha256(file_path.read_bytes()).hexdigest()
    except OSError:
        return None


def compute_directory_fingerprint(
    package_dir: Path,
    *,
    exclude_marker: bool = True,
    max_files: int = DEFAULT_HASH_MAX_FILES,
) -> str:
    """Fast stat-only fingerprint (rel_path, size, mtime_ns) for safe incremental discovery.

    Any added, deleted, resized, or modified file changes the fingerprint, forcing
    a full content SHA-256 recomputation. Never trusts directory mtime alone.
    """
    resolved_root = package_dir.resolve()
    items: List[Tuple[str, int, int]] = []

    def _walk(current: Path, rel_prefix: str) -> None:
        if len(items) >= max_files:
            return
        try:
            entries = sorted(os.scandir(current), key=lambda e: e.name)
        except OSError:
            return
        for entry in entries:
            if len(items) >= max_files:
                break
            name = entry.name
            if name in {"__pycache__", ".git"}:
                continue
            rel = f"{rel_prefix}/{name}" if rel_prefix else name
            try:
                if entry.is_symlink():
                    if not is_path_within(Path(entry.path), resolved_root):
                        continue
                if entry.is_dir(follow_symlinks=False):
                    _walk(Path(entry.path), rel)
                elif entry.is_file(follow_symlinks=False):
                    if exclude_marker and name == MANAGED_MARKER_FILE:
                        continue
                    st = entry.stat(follow_symlinks=False)
                    items.append((rel, int(st.st_size), int(st.st_mtime_ns)))
            except OSError:
                continue

    _walk(resolved_root, "")
    hasher = hashlib.sha256()
    for rel, size, mtime_ns in items:
        hasher.update(f"{rel}\x00{size}\x00{mtime_ns}\n".encode("utf-8"))
    return hasher.hexdigest()
