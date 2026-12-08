"""Task-aware, bounded repository context retrieval.

The initial context is a ranked evidence pack, not a full repository dump. The
agent's read_file/search_text tools remain the source of truth for deeper inspection.
"""
from __future__ import annotations

import ast
import os
import posixpath
import re
from pathlib import Path
from typing import List

SKIP_DIRS = {
    "node_modules", ".git", "venv", ".venv", "env", "__pycache__", "dist", "build",
    ".next", ".turbo", ".nuxt", "coverage", ".idea", ".vscode", "site-packages",
    ".pytest_cache", ".mypy_cache", "target", "bin", "obj", ".cache", "out", "vendor",
    ".venv", ".tox", ".ruff_cache", ".angular", ".svelte-kit", "Pods", "DerivedData",
}
KEY_FILES = {
    "readme.md", "readme", "readme.txt", "package.json", "requirements.txt",
    "pyproject.toml", "setup.py", "setup.cfg", "go.mod", "cargo.toml", "pom.xml",
    "build.gradle", "composer.json", "gemfile", "next.config.ts", "next.config.js",
    "vite.config.ts", "tsconfig.json", "dockerfile", "docker-compose.yml",
    "docker-compose.yaml", ".env.example", "makefile", "pubspec.yaml",
}
SOURCE_EXTENSIONS = {
    ".py", ".pyi", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".json",
    ".md", ".mdx", ".yml", ".yaml", ".toml", ".sql", ".html", ".css", ".scss",
    ".java", ".kt", ".go", ".rs", ".cs", ".php", ".rb", ".sh", ".ps1",
    ".graphql", ".prisma", ".xml", ".txt",
}
STOP_WORDS = {
    "the", "and", "for", "with", "from", "that", "this", "into", "when", "where",
    "what", "which", "then", "than", "have", "has", "had", "are", "was", "were",
    "will", "would", "could", "should", "can", "not", "all", "any", "only", "use",
    "using", "used", "make", "made", "need", "want", "please", "task", "project",
    "forge", "file", "files", "code", "current", "existing", "implement", "change",
    "update", "fix", "add", "build", "create", "work", "working",
}
MAX_FILES_SCANNED = 1_500
MAX_SCAN_BYTES = 8 * 1024 * 1024
MAX_FILE_SCAN_BYTES = 256 * 1024
MAX_FILE_EXCERPT_CHARS = 4_000
MAX_TREE_ENTRIES = 120
SENSITIVE_NAME_PARTS = ("secret", "credential", "private_key", "id_rsa", "keystore", ".pem", ".p12", ".pfx")
ALLOW_HIDDEN_DIRS = {".github", ".devcontainer", ".husky", ".changeset"}


def _is_contained(child: Path, root: Path) -> bool:
    try:
        child.resolve().relative_to(root)
        return True
    except Exception:
        return False


def _query_terms(query: str) -> set[str]:
    raw = re.findall(r"[A-Za-z][A-Za-z0-9_]{2,}", query or "")
    terms = {term.lower() for term in raw if term.lower() not in STOP_WORDS}
    # Keep the set deliberately small; broad requests should not match everything.
    return set(sorted(terms, key=lambda item: (-len(item), item))[:32])


def _token_estimate(text: str) -> int:
    return (len(text) + 3) // 4


def _walk_candidates(root: Path) -> tuple[list[tuple[str, Path]], list[str]]:
    candidates: list[tuple[str, Path]] = []
    tree: list[str] = []
    scanned = 0
    scanned_bytes = 0

    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current = Path(dirpath)
        if not _is_contained(current, root):
            dirnames[:] = []
            continue
        dirnames[:] = sorted(
            name for name in dirnames
            if name not in SKIP_DIRS and (not name.startswith(".") or name in ALLOW_HIDDEN_DIRS)
            and _is_contained(current / name, root)
        )
        relative_dir = current.relative_to(root)
        depth = 0 if str(relative_dir) == "." else len(relative_dir.parts)
        if depth > 5:
            dirnames[:] = []
            continue

        for name in sorted(filenames):
            path = current / name
            if not _is_contained(path, root):
                continue
            relative = path.relative_to(root).as_posix()
            if len(tree) < MAX_TREE_ENTRIES:
                tree.append(relative)
            lower_name = name.lower()
            if name.startswith(".") and lower_name not in KEY_FILES:
                continue
            if any(marker in lower_name for marker in SENSITIVE_NAME_PARTS):
                continue
            if lower_name not in KEY_FILES and path.suffix.lower() not in SOURCE_EXTENSIONS:
                continue
            try:
                size = path.stat().st_size
            except OSError:
                continue
            if size <= 0 or size > MAX_FILE_SCAN_BYTES:
                continue
            if scanned >= MAX_FILES_SCANNED or scanned_bytes + size > MAX_SCAN_BYTES:
                continue
            candidates.append((relative, path))
            scanned += 1
            scanned_bytes += size
        if scanned >= MAX_FILES_SCANNED:
            break
    return candidates, tree


def _score_file(relative: str, content: str, terms: set[str]) -> float:
    if not terms:
        return 0.0
    path_text = relative.lower().replace("/", " ").replace("_", " ").replace("-", " ")
    path_hits = sum(1 for term in terms if term in path_text)
    content_lower = content.lower()
    content_hits = sum(content_lower.count(term) for term in terms)
    # File-path matches are stronger than incidental mentions in source text.
    return path_hits * 12.0 + min(content_hits, 40) * 1.4


def _matching_excerpt(content: str, terms: set[str], *, key_file: bool) -> str:
    lines = content.splitlines()
    if not lines:
        return ""
    matching = [
        index for index, line in enumerate(lines)
        if any(term in line.lower() for term in terms)
    ] if terms else []
    selected: set[int] = set()

    if key_file:
        selected.update(range(min(24, len(lines))))
    for index in matching[:40]:
        selected.update(range(max(0, index - 2), min(len(lines), index + 3)))

    if not selected:
        selected.update(range(min(12, len(lines))))
    ordered = sorted(selected)
    output: list[str] = []
    previous = -2
    for index in ordered:
        if index > previous + 1:
            output.append("    …")
        output.append(f"{index + 1:>5}: {lines[index]}")
        previous = index
        if sum(len(item) + 1 for item in output) >= MAX_FILE_EXCERPT_CHARS:
            output.append("    … (file excerpt capped)")
            break
    return "\n".join(output)[:MAX_FILE_EXCERPT_CHARS]



def _symbol_score(name: str, signature: str, terms: set[str]) -> float:
    if not terms:
        return 0.0
    normalized = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", f"{name} {signature}").lower()
    hits = sum(1 for term in terms if term in normalized)
    return hits * 5.0


def _extract_python_symbols(relative: str, content: str, terms: set[str]) -> list[tuple[float, str, int, int, str]]:
    """Return matching Python definitions/imports as (score, label, start, end, excerpt)."""
    try:
        tree = ast.parse(content)
    except (SyntaxError, ValueError, TypeError):
        return []
    lines = content.splitlines()
    found: list[tuple[float, str, int, int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = node.name
            start = node.lineno
            end = getattr(node, "end_lineno", start) or start
            kind = "class" if isinstance(node, ast.ClassDef) else "async function" if isinstance(node, ast.AsyncFunctionDef) else "function"
            signature = lines[start - 1].strip() if start <= len(lines) else name
            score = _symbol_score(name, signature, terms)
            if score <= 0:
                continue
            # Keep definition excerpts useful but bounded; full-file inspection remains tool-driven.
            clipped_end = min(end, start + 35, len(lines))
            excerpt = "\n".join(f"{i + 1:>5}: {lines[i]}" for i in range(start - 1, clipped_end))
            if end > clipped_end:
                excerpt += "\n      ? (symbol body clipped)"
            found.append((score, f"{kind} {name}", start, clipped_end, excerpt[:2_200]))
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [alias.name for alias in node.names]
            module = getattr(node, "module", None) or ""
            label = f"import {module} {', '.join(names)}".strip()
            score = _symbol_score(label, label, terms)
            if score > 0:
                start = node.lineno
                found.append((score * 0.65, label, start, start, f"{start:>5}: {lines[start - 1].strip()}"))
    return found


_JS_SYMBOL_PATTERNS = (
    ("class", re.compile(r"^\s*(?:export\s+)?(?:default\s+)?class\s+([A-Za-z_$][\w$]*)", re.M)),
    ("function", re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)", re.M)),
    ("function", re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>", re.M)),
    ("function", re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?function\b", re.M)),
    ("type", re.compile(r"^\s*export\s+(?:default\s+)?(?:interface|type|enum)\s+([A-Za-z_$][\w$]*)", re.M)),
)


def _extract_js_symbols(content: str, terms: set[str]) -> list[tuple[float, str, int, int, str]]:
    lines = content.splitlines()
    found: list[tuple[float, str, int, int, str]] = []
    for kind, pattern in _JS_SYMBOL_PATTERNS:
        for match in pattern.finditer(content):
            name = match.group(1)
            start = content.count("\n", 0, match.start(1)) + 1
            # Capture a concise declaration window, not an unreliable brace-matched body.
            end = min(len(lines), start + 11)
            signature = lines[start - 1].strip() if start <= len(lines) else name
            score = _symbol_score(name, signature, terms)
            if score <= 0:
                continue
            excerpt = "\n".join(f"{i + 1:>5}: {lines[i]}" for i in range(start - 1, end))
            found.append((score, f"{kind} {name}", start, end, excerpt[:1_200]))
    import_pattern = re.compile(r"^\s*import\s+(.+?)\s+from\s+['\"]([^'\"]+)['\"]", re.M)
    for match in import_pattern.finditer(content):
        imported = re.sub(r"[{}]", "", match.group(1)).strip()
        label = f"import {imported} from {match.group(2)}"
        score = _symbol_score(label, label, terms)
        if score > 0:
            start = content.count("\n", 0, match.start(1)) + 1
            found.append((score * 0.65, label, start, start, f"{start:>5}: {lines[start - 1].strip()}"))
    return found


def _extract_matching_symbols(relative: str, content: str, terms: set[str]) -> list[tuple[float, str, int, int, str]]:
    suffix = Path(relative).suffix.lower()
    if suffix in {".py", ".pyi"}:
        return _extract_python_symbols(relative, content, terms)
    if suffix in {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}:
        return _extract_js_symbols(content, terms)
    return []


def _resolve_module_file(module: str, known_files: set[str]) -> str | None:
    module_path = module.replace(".", "/").strip("/")
    if not module_path:
        return None
    for candidate in (f"{module_path}.py", f"{module_path}/__init__.py"):
        if candidate in known_files:
            return candidate
    return None


def _python_import_edges(relative: str, content: str, known_files: set[str]) -> list[tuple[str, list[str], int]]:
    try:
        tree = ast.parse(content)
    except (SyntaxError, ValueError, TypeError):
        return []
    current = Path(relative)
    package_parts = list(current.parent.parts) if str(current.parent) != "." else []
    edges: list[tuple[str, list[str], int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                target = _resolve_module_file(alias.name, known_files)
                if target:
                    edges.append((target, [alias.asname or alias.name.split(".")[-1]], node.lineno))
        elif isinstance(node, ast.ImportFrom):
            # Absolute imports start at the workspace root; relative imports
            # resolve from the current package and climb by their dot level.
            parts = package_parts[:] if node.level else []
            if node.level:
                trim = max(0, node.level - 1)
                parts = parts[: max(0, len(parts) - trim)]
            module_parts = parts + (node.module.split(".") if node.module else [])
            module_name = ".".join(part for part in module_parts if part)
            target = _resolve_module_file(module_name, known_files)
            if not target and node.module:
                target = _resolve_module_file(".".join(module_parts), known_files)
            if target:
                names = [alias.asname or alias.name for alias in node.names]
                edges.append((target, names, node.lineno))
    return edges


_JS_IMPORT_EDGE = re.compile(
    r"^\s*import\s+(?P<names>.+?)\s+from\s+['\"](?P<module>\.[^'\"]+)['\"]",
    re.M,
)


def _resolve_js_module(relative: str, module: str, known_files: set[str]) -> str | None:
    base = posixpath.normpath(posixpath.join(posixpath.dirname(relative), module))
    candidates = [base, *(base + ext for ext in (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")),
                  *(f"{base}/index{ext}" for ext in (".ts", ".tsx", ".js", ".jsx"))]
    return next((candidate for candidate in candidates if candidate in known_files), None)


def _js_import_edges(relative: str, content: str, known_files: set[str]) -> list[tuple[str, list[str], int]]:
    edges: list[tuple[str, list[str], int]] = []
    for match in _JS_IMPORT_EDGE.finditer(content):
        target = _resolve_js_module(relative, match.group("module"), known_files)
        if not target:
            continue
        raw_names = re.sub(r"\bas\b", ",", match.group("names"))
        names = [part.strip() for part in re.sub(r"[{}*]", "", raw_names).split(",") if part.strip()]
        line = content.count("\n", 0, match.start("module")) + 1
        edges.append((target, names, line))
    return edges


def _build_cross_file_relationships(
    records: list[tuple[str, str, list[tuple[float, str, int, int, str]]]],
) -> list[str]:
    """Build bounded, best-effort import and call-site edges across scanned files."""
    if len(records) < 2:
        return []
    known_files = {relative for relative, _content, _symbols in records}
    definitions: dict[str, list[tuple[str, int, str]]] = {}
    for relative, _content, symbols in records:
        for _score, label, start, _end, _excerpt in symbols:
            if label.startswith(("class ", "function ", "async function ")):
                name = label.split(" ", 1)[1]
                definitions.setdefault(name, []).append((relative, start, label))

    relationships: list[str] = []
    for relative, content, _symbols in records:
        suffix = Path(relative).suffix.lower()
        imports = (
            _python_import_edges(relative, content, known_files)
            if suffix in {".py", ".pyi"}
            else _js_import_edges(relative, content, known_files)
            if suffix in {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}
            else []
        )
        for target, imported_names, line in imports:
            target_names = {
                name for name, locations in definitions.items()
                if any(location[0] == target for location in locations)
            }
            matched = sorted(set(imported_names) & target_names)
            if matched:
                relationships.append(
                    f"IMPORT: {relative}:L{line} imports {', '.join(matched)} from {target}"
                )

    # Only trace call sites for symbols selected as task-relevant definitions.
    for name, locations in definitions.items():
        for target, definition_line, _label in locations:
            for source, content, _symbols in records:
                if source == target:
                    continue
                suffix = Path(source).suffix.lower()
                if suffix in {".py", ".pyi"}:
                    try:
                        tree = ast.parse(content)
                    except (SyntaxError, ValueError, TypeError):
                        continue
                    lines = sorted({
                        node.lineno
                        for node in ast.walk(tree)
                        if isinstance(node, ast.Call)
                        and (
                            isinstance(node.func, ast.Name) and node.func.id == name
                            or isinstance(node.func, ast.Attribute) and node.func.attr == name
                        )
                    })
                elif suffix in {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}:
                    pattern = re.compile(rf"(?<![\w$]){re.escape(name)}\s*\(")
                    lines = sorted({
                        content.count("\n", 0, match.start()) + 1
                        for match in pattern.finditer(content)
                    })
                else:
                    lines = []
                for line in lines[:4]:
                    relationships.append(
                        f"CALL SITE: {source}:L{line} -> {target}:{name} (definition L{definition_line})"
                    )
                    if len(relationships) >= 24:
                        return relationships
    return relationships

def _source_imports(relative: str, content: str, known_files: set[str]) -> list[tuple[str, list[str], int]]:
    suffix = Path(relative).suffix.lower()
    if suffix in {".py", ".pyi"}:
        return _python_import_edges(relative, content, known_files)
    if suffix in {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}:
        return _js_import_edges(relative, content, known_files)
    return []


def _source_call_lines(relative: str, content: str, name: str) -> list[int]:
    suffix = Path(relative).suffix.lower()
    if suffix in {".py", ".pyi"}:
        try:
            tree = ast.parse(content)
        except (SyntaxError, ValueError, TypeError):
            return []
        return sorted({
            node.lineno for node in ast.walk(tree)
            if isinstance(node, ast.Call) and (
                isinstance(node.func, ast.Name) and node.func.id == name
                or isinstance(node.func, ast.Attribute) and node.func.attr == name
            )
        })
    if suffix in {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}:
        pattern = re.compile(rf"(?<![\w$]){re.escape(name)}\s*\(")
        return sorted({
            content.count("\n", 0, match.start()) + 1
            for match in pattern.finditer(content)
        })
    return []


def _is_test_source(relative: str) -> bool:
    path = Path(relative)
    name = path.name.lower()
    return (
        "tests" in {part.lower() for part in path.parts}
        or name.startswith("test_")
        or name.endswith((".test.py", ".spec.py", ".test.js", ".spec.js", ".test.jsx", ".spec.jsx",
                          ".test.ts", ".spec.ts", ".test.tsx", ".spec.tsx"))
    )


def _impact_criticality(path: str) -> tuple[int, str]:
    """Return a deterministic criticality boost and reason from path semantics."""
    normalized = path.lower().replace("\\", "/")
    critical_patterns = (
        ("auth/security", ("auth", "security", "permission", "policy", "credential", "crypto")),
        ("API boundary", ("/api/", "routes", "controller", "endpoint", "websocket")),
        ("data/schema", ("/models/", "migration", "schema", "database", "repository", "sql")),
        ("execution/runtime", ("runtime", "execution", "workflow", "orchestr", "scheduler", "recovery")),
        ("provider routing", ("provider", "router", "inference", "llm")),
        ("shared contract", ("shared", "interface", "protocol", "types", "contracts")),
    )
    for reason, markers in critical_patterns:
        if any(marker in normalized for marker in markers):
            return 4, reason
    return 0, "ordinary application code"


def _build_change_impact(
    records: list[tuple[str, str, list[tuple[float, str, int, int, str]]]],
    *,
    max_targets: int = 12,
) -> list[str]:
    """Estimate and risk-rank direct impact from bounded imports, definitions, calls, and tests."""
    if len(records) < 2:
        return []
    known_files = {relative for relative, _content, _symbols in records}
    definitions: list[tuple[str, str, int]] = []
    for relative, _content, symbols in records:
        for _score, label, start, _end, _excerpt in symbols:
            if label.startswith(("class ", "function ", "async function ")):
                definitions.append((relative, label.split(" ", 1)[1], start))
    if not definitions:
        return []

    content_by_file = {relative: content for relative, content, _symbols in records}
    impact: list[str] = []
    linked_tests: set[str] = set()
    seen_targets: set[tuple[str, str, int]] = set()
    overall_priority: list[tuple[int, str]] = []

    for target, name, definition_line in definitions:
        target_key = (target, name, definition_line)
        if target_key in seen_targets:
            continue
        seen_targets.add(target_key)
        impact.append(f"TARGET: {target}:L{definition_line} {name}")

        dependencies = _source_imports(target, content_by_file[target], known_files)
        dependency_files = {dependency for dependency, _names, _line in dependencies}
        for dependency, imported_names, line in dependencies[:4]:
            impact.append(
                f"DEPENDS ON: {target}:L{line} imports {', '.join(imported_names[:4])} from {dependency}"
            )

        production_importers: set[str] = set()
        production_callers: set[str] = set()
        target_tests: set[str] = set()
        direct_calls = 0
        for source, content, _symbols in records:
            if source == target:
                continue
            is_test = _is_test_source(source)
            source_imports = _source_imports(source, content, known_files)
            imported_here = [
                (line, imported_names) for imported_target, imported_names, line in source_imports
                if imported_target == target and name in imported_names
            ]
            call_lines = _source_call_lines(source, content, name)
            if imported_here:
                for line, _names in imported_here[:2]:
                    label = "TEST IMPORT" if is_test else "IMPORTER"
                    impact.append(f"{label}: {source}:L{line} -> {target}:{name}")
                    if is_test:
                        target_tests.add(source)
                    else:
                        production_importers.add(source)
            if call_lines:
                for line in call_lines[:2]:
                    label = "TEST CALL" if is_test else "CALLER"
                    impact.append(f"{label}: {source}:L{line} -> {target}:{name}")
                    if is_test:
                        target_tests.add(source)
                    else:
                        production_callers.add(source)
                        direct_calls += 1
            if len(impact) >= 42:
                break

        linked_tests.update(target_tests)
        criticality_boost, criticality_reason = _impact_criticality(target)
        score = criticality_boost + min(8, len(production_callers) * 2) + min(4, len(production_importers))
        if len(dependency_files) >= 3:
            score += 2
        elif dependency_files:
            score += 1
        if criticality_boost >= 4:
            risk = "CRITICAL"
        elif score >= 7:
            risk = "HIGH"
        elif score >= 3:
            risk = "MEDIUM"
        else:
            risk = "LOW"
        overall_priority.append((score, f"{target}:{name} ({risk})"))
        impact.append(
            f"RISK: {risk} (heuristic score {score}; {criticality_reason})"
        )
        impact.append(
            f"BLAST RADIUS: {1 + len(dependency_files) + len(production_importers | production_callers) + len(target_tests)} files, "
            f"{direct_calls} direct production callsites, {len(production_importers)} importers"
        )
        if target_tests:
            impact.append(f"VALIDATION: {len(target_tests)} directly linked test file(s) found")
            impact.append("PRIORITY TESTS: " + ", ".join(sorted(target_tests)[:5]))
        else:
            impact.append("VALIDATION GAP: no direct tests detected; search for indirect/integration coverage")
            impact.append("PRIORITY TESTS: locate or add focused unit and integration tests before editing")
        if risk in {"CRITICAL", "HIGH"}:
            impact.append("REVIEW BEFORE EDIT: inspect every caller/importer, contracts, and rollback/migration implications")
        if len(impact) >= 42 or len(seen_targets) >= max_targets:
            break

    if linked_tests:
        impact.append("AFFECTED TEST FILES: " + ", ".join(sorted(linked_tests)[:12]))
    else:
        impact.append("AFFECTED TEST FILES: no direct static test links found; locate and run relevant tests manually")
    if overall_priority:
        highest = sorted(overall_priority, key=lambda item: (-item[0], item[1]))[:5]
        impact.append("HIGHEST-RISK TARGETS: " + "; ".join(label for _score, label in highest))
    impact.append("Confidence: heuristic static estimate, not a probability or complete dependency graph; test links indicate coverage, not safety.")
    return impact[:64]


def repository_context_budget(
    context_window: int,
    task_text: str = "",
    fixed_context: str = "",
    *,
    history_reserve_tokens: int | None = None,
) -> int:
    """Allocate a small initial repository-evidence budget after fixed prompt costs."""
    window = max(2_048, int(context_window or 32_000))
    fixed_tokens = _token_estimate(task_text) + _token_estimate(fixed_context)
    output_reserve = max(1_024, int(window * 0.18))
    history_reserve = (
        min(7_000, int(window * 0.20))
        if history_reserve_tokens is None
        else max(0, int(history_reserve_tokens))
    )
    remaining = max(0, window - fixed_tokens - output_reserve - history_reserve)
    preferred = min(4_000, max(256, int(window * 0.08)))
    return min(preferred, remaining)


def build_repo_context(
    root_path: str,
    query: str = "",
    max_tokens: int = 3_500,
) -> str:
    """Build a ranked repository evidence pack for the supplied task query.

    Only bounded source/config/documentation files are scanned. Relevant excerpts
    include relative paths and line numbers. The result is never treated as a
    complete repository view; tools should be used to inspect authoritative files.
    """
    if not root_path or root_path == ".":
        return ""
    try:
        root = Path(root_path).resolve()
    except Exception:
        return ""
    if not root.exists() or not root.is_dir():
        return ""

    budget_chars = max(0, int(max_tokens)) * 4
    if budget_chars < 256:
        return ""
    terms = _query_terms(query)
    candidates, tree = _walk_candidates(root)

    ranked: list[tuple[float, str, Path, str, bool, list[tuple[float, str, int, int, str]]]] = []
    relationship_records: list[tuple[str, str, list[tuple[float, str, int, int, str]]]] = []
    for relative, path in candidates:
        is_key = path.name.lower() in KEY_FILES or path.name.lower().startswith("readme")
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except (OSError, UnicodeError):
            continue
        if "\x00" in content[:2_000]:
            continue
        symbols = _extract_matching_symbols(relative, content, terms)
        symbol_bonus = min(12.0, max((item[0] for item in symbols), default=0.0) * 0.45)
        score = _score_file(relative, content, terms) + symbol_bonus
        if is_key:
            score += 8.0
        # Keep every bounded source file for relationship tracing: a caller may
        # not contain task keywords even when it invokes a relevant definition.
        relationship_records.append((relative, content, symbols))
        if score <= 0 and terms:
            continue
        ranked.append((score, relative, path, content, is_key, symbols))

    ranked.sort(key=lambda item: (-item[0], item[1].lower()))
    output = [
        f"PROJECT ROOT: {root}",
        "TASK-RELEVANT REPOSITORY EVIDENCE (ranked excerpts; not an exhaustive snapshot):",
        "Use read_file/search_text to inspect authoritative full files before editing.",
        "",
        "PROJECT FILE INVENTORY (bounded):",
    ]
    inventory_budget = min(1_000, budget_chars // 5)
    inventory_used = 0
    for item in tree[:MAX_TREE_ENTRIES]:
        line = f"- {item}"
        if inventory_used + len(line) + 1 > inventory_budget:
            output.append("- … inventory truncated")
            break
        output.append(line)
        inventory_used += len(line) + 1

    used_chars = sum(len(line) + 1 for line in output)
    impact = _build_change_impact(relationship_records)
    if impact:
        impact_block = (
            "\nCHANGE IMPACT (static estimate; inspect before editing):\n"
            + "\n".join(impact)
        )[:2_200]
        if used_chars + len(impact_block) + 1 < budget_chars:
            output.append(impact_block)
            used_chars += len(impact_block) + 1

    relationships = _build_cross_file_relationships(relationship_records)
    if relationships:
        relationship_block = (
            "\nCROSS-FILE SYMBOL RELATIONSHIPS (best-effort static links; verify before editing):\n"
            + "\n".join(relationships[:18])
        )[:1_600]
        if used_chars + len(relationship_block) + 1 < budget_chars:
            output.append(relationship_block)
            used_chars += len(relationship_block) + 1
    included = 0
    for score, relative, _path, content, is_key, symbols in ranked:
        excerpt = _matching_excerpt(content, terms, key_file=is_key)
        symbol_blocks: list[str] = []
        for symbol_score, label, start, end, symbol_excerpt in sorted(
            symbols, key=lambda item: (-item[0], item[2], item[1])
        )[:5]:
            symbol_blocks.append(
                f"  [{label}; lines {start}-{end}; symbol relevance={symbol_score:.1f}]\n{symbol_excerpt}"
            )
        symbol_section = (
            "\nMATCHING SYMBOLS (definition-level evidence; verify full source before edits):\n"
            + "\n\n".join(symbol_blocks)
            if symbol_blocks else ""
        )
        if not excerpt and not symbol_section:
            continue
        block = f"\n--- {relative} (relevance={score:.1f}) ---{symbol_section}\n\nLEXICAL EXCERPTS:\n{excerpt}"
        if used_chars + len(block) + 1 > budget_chars:
            remaining = budget_chars - used_chars
            if remaining > 300:
                output.append(block[:remaining] + "\n… (repository context budget reached)")
            break
        output.append(block)
        used_chars += len(block) + 1
        included += 1

    if included == 0:
        output.append("\nNo source excerpts matched the task terms. Use the file inventory and search_text/read_file tools.")
    result = "\n".join(output)
    return result[:budget_chars]
