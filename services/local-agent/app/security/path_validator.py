"""Path validation and security enforcement for workspace containment.

Security note (TOCTOU):
    Validating a path and then opening/writing it in a separate syscall has an
    inherent OS-level time-of-check/time-of-use window if a concurrent local
    process swaps a directory or symlink between validation and I/O. Operating
    on the returned canonical Path from ``PathValidator.resolve_and_validate``
    narrows that window, but Python's cross-platform ``pathlib`` API on Windows
    does not provide atomic ``openat(..., O_NOFOLLOW)`` guarantees.
"""

from __future__ import annotations

import fnmatch
import os
import re
from pathlib import Path

_WINDOWS_DRIVE_PREFIX = re.compile(r"^[A-Za-z]:")
_WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def _norm_for_compare(p: Path) -> Path:
    """Normalize path casing for containment comparison (case-insensitive on Windows)."""
    return Path(os.path.normcase(str(p)))


def _canonicalize_with_ancestors(path: str | Path) -> Path:
    """Resolve existing ancestors (including symlinks) and append any nonexistent tail.

    This guarantees parent-directory symlinks are resolved even when the leaf
    file or nested parent directories do not exist yet.
    """
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = Path(os.path.abspath(str(p)))

    tail: list[str] = []
    cur = p
    while not (cur.exists() or cur.is_symlink()):
        parent = cur.parent
        if parent == cur:
            break
        tail.append(cur.name)
        cur = parent

    resolved_base = cur.resolve(strict=False)
    for part in reversed(tail):
        resolved_base = resolved_base / part
    return resolved_base


def canonicalize_path(path: str | Path) -> str:
    """Resolve symlinks and return a normalized, absolute filesystem path."""
    return str(_canonicalize_with_ancestors(path))


def check_traversal(path: str | Path) -> bool:
    """Check if a raw path string contains unsafe traversal or Windows path tricks.

    Returns:
        True if an unsafe pattern is detected, False otherwise.
    """
    raw_str = str(path)
    if not raw_str or not raw_str.strip():
        return True

    # Reject null bytes and ASCII control characters.
    if any(ord(ch) < 32 for ch in raw_str):
        return True

    # Reject UNC paths (\\server\share, //server/share) and Windows device paths (\\?\, \\.\).
    if raw_str.startswith("\\\\") or raw_str.startswith("//"):
        return True

    # Reject Windows Alternate Data Streams (any colon other than a leading drive letter).
    remainder = _WINDOWS_DRIVE_PREFIX.sub("", raw_str, count=1)
    if ":" in remainder:
        return True

    # Reject explicit '..' traversal segments and Windows reserved device names.
    normalized_slashes = remainder.replace("\\", "/")
    parts = [seg for seg in normalized_slashes.split("/") if seg]
    for seg in parts:
        if seg == "..":
            return True
        # Strip trailing dots/spaces Windows silently ignores when matching device names.
        cleaned = seg.rstrip(" .")
        stem = cleaned.split(".", 1)[0].upper()
        if stem in _WINDOWS_RESERVED_NAMES:
            return True

    return False


def _is_within_any_root(candidate: Path, resolved_roots: list[Path]) -> bool:
    """Return True iff candidate is equal to or inside at least one resolved root."""
    norm_candidate = _norm_for_compare(candidate)
    for root in resolved_roots:
        norm_root = _norm_for_compare(root)
        try:
            if norm_candidate == norm_root or norm_candidate.is_relative_to(norm_root):
                return True
        except ValueError:
            continue
    return False


def _resolve_approved_roots(approved_roots: list[str | Path]) -> list[Path]:
    resolved: list[Path] = []
    for root in approved_roots:
        if not str(root).strip():
            continue
        resolved.append(_canonicalize_with_ancestors(root))
    return resolved


def check_symlink_escape(path: str | Path, approved_roots: list[str | Path]) -> bool:
    """Check if the target or any existing ancestor is a symlink escaping approved roots.

    Returns:
        True if a symlink escape (or unresolvable symlink) is detected, False if safe.
    """
    resolved_roots = _resolve_approved_roots(approved_roots)
    if not resolved_roots:
        return True

    target = Path(path).expanduser()
    if not target.is_absolute():
        target = Path(os.path.abspath(str(target)))

    # Inspect the target itself and every ancestor up to the filesystem root.
    cur = target
    checked: set[Path] = set()
    while cur not in checked:
        checked.add(cur)
        try:
            if cur.is_symlink():
                real_target = cur.resolve(strict=False)
                if not _is_within_any_root(real_target, resolved_roots):
                    return True
        except (OSError, RuntimeError):
            return True
        if cur.parent == cur:
            break
        cur = cur.parent

    return False


def is_protected_file(path: str | Path, patterns: list[str]) -> bool:
    """Check whether a path (or any of its components) matches protected sensitive patterns."""
    if not patterns:
        return False

    p = Path(path)
    filename_lower = p.name.lower()
    full_lower = str(p).replace("\\", "/").lower()
    parts_lower = [part.lower() for part in p.parts]

    for pattern in patterns:
        pat_lower = pattern.lower()
        if fnmatch.fnmatchcase(filename_lower, pat_lower):
            return True
        if fnmatch.fnmatchcase(full_lower, pat_lower):
            return True
        if any(fnmatch.fnmatchcase(part, pat_lower) for part in parts_lower):
            return True
        # Match dot-prefixed families like .env.production when pattern is ".env"
        if pat_lower.startswith(".") and (
            filename_lower == pat_lower or filename_lower.startswith(f"{pat_lower}.")
        ):
            return True
    return False


def resolve_and_validate_path(
    path: str | Path,
    approved_roots: list[str | Path],
    protected_patterns: list[str] | None = None,
    allow_nonexistent: bool = True,
) -> Path:
    """Validate and return the canonical Path inside approved_roots, or raise PermissionError."""
    if not approved_roots:
        raise PermissionError(f"No approved workspaces configured. Access denied to path: {path}")

    if check_traversal(path):
        raise PermissionError(f"Unsafe path syntax or traversal rejected: {path}")

    resolved_roots = _resolve_approved_roots(approved_roots)
    if not resolved_roots:
        raise PermissionError(f"No valid approved workspaces configured. Access denied to path: {path}")

    try:
        raw_target = Path(path).expanduser()
        if not raw_target.is_absolute():
            raw_target = Path(os.path.abspath(str(raw_target)))

        if not allow_nonexistent and not raw_target.exists():
            raise PermissionError(f"Target path does not exist: {path}")

        # Reject symlinks (target or any ancestor) escaping approved roots.
        if check_symlink_escape(raw_target, resolved_roots):
            raise PermissionError(f"Symlink escape outside approved workspaces rejected: {path}")

        canonical_target = _canonicalize_with_ancestors(raw_target)

        if not _is_within_any_root(canonical_target, resolved_roots):
            raise PermissionError(f"Path outside approved workspaces: {path}")

        # Check protected patterns on both raw path and canonical resolved path.
        if protected_patterns and (
            is_protected_file(raw_target, protected_patterns)
            or is_protected_file(canonical_target, protected_patterns)
        ):
            raise PermissionError(f"Access to protected file denied: {path}")

        return canonical_target
    except PermissionError:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        raise PermissionError(f"Invalid path '{path}': {exc}") from exc


def validate_path(
    path: str | Path,
    approved_roots: list[str | Path],
    protected_patterns: list[str] | None = None,
    allow_nonexistent: bool = True,
) -> bool:
    """Validate that a path is safe, contained inside approved roots, and not protected."""
    try:
        resolve_and_validate_path(
            path,
            approved_roots,
            protected_patterns=protected_patterns,
            allow_nonexistent=allow_nonexistent,
        )
        return True
    except PermissionError:
        return False


class PathValidator:
    """Security validator for workspace path boundaries."""

    def __init__(
        self,
        approved_workspaces: list[str] | None = None,
        protected_patterns: list[str] | None = None,
    ) -> None:
        self.approved_workspaces = approved_workspaces if approved_workspaces is not None else []
        self.protected_patterns = protected_patterns or [
            ".env",
            ".env.*",
            "*.pem",
            "*.key",
            "id_rsa",
            "id_rsa.*",
            "id_ed25519",
            "id_ed25519.*",
            "*.pfx",
            "*.p12",
        ]

    def resolve_and_validate(self, path: str | Path, allow_nonexistent: bool = True) -> Path:
        """Validate path containment and return the canonical Path.

        Raises:
            PermissionError: If path is unsafe, outside approved workspaces, or protected.
        """
        return resolve_and_validate_path(
            path,
            self.approved_workspaces,
            protected_patterns=self.protected_patterns,
            allow_nonexistent=allow_nonexistent,
        )

    def resolve_for_write(
        self, path: str | Path, allow_nonexistent: bool = True, allow_root: bool = True
    ) -> Path:
        """Like resolve_and_validate, but also refuse Git internals (hooks/config execute code)."""
        resolved = self.resolve_and_validate(path, allow_nonexistent=allow_nonexistent)
        if any(part.rstrip(" .").lower() == ".git" for part in resolved.parts):
            raise PermissionError(f"Writing inside .git is not permitted: {path}")
        if not allow_root and _norm_for_compare(resolved) in map(
            _norm_for_compare, _resolve_approved_roots(self.approved_workspaces)
        ):
            raise PermissionError(f"An approved workspace root cannot be deleted or renamed: {path}")
        return resolved

    def validate(self, path: str | Path, allow_nonexistent: bool = True) -> bool:
        """Validate path containment within approved workspaces.

        Raises:
            PermissionError: If path is not inside approved workspaces or is invalid.
        """
        self.resolve_and_validate(path, allow_nonexistent=allow_nonexistent)
        return True

    def is_valid(self, path: str | Path, allow_nonexistent: bool = True) -> bool:
        """Check if path is valid without raising an exception."""
        if not self.approved_workspaces:
            return False
        return validate_path(
            path,
            self.approved_workspaces,
            self.protected_patterns,
            allow_nonexistent=allow_nonexistent,
        )

    def is_protected(self, path: str | Path) -> bool:
        """Check if path matches protected patterns."""
        return is_protected_file(path, self.protected_patterns)
