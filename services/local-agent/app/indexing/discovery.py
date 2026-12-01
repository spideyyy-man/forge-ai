"""Codebase discovery: language classification, frameworks, and dependency parsing."""
import os
import json
import logging
from pathlib import Path
from typing import Dict, Any, List

logger = logging.getLogger(__name__)

LANGUAGE_EXTENSIONS = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript (React)",
    ".js": "JavaScript",
    ".jsx": "JavaScript (React)",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".cpp": "C++",
    ".c": "C",
    ".cs": "C#",
    ".rb": "Ruby",
    ".php": "PHP",
    ".html": "HTML",
    ".css": "CSS",
    ".sql": "SQL",
}

IGNORED_DIRS = {".git", "node_modules", ".next", "venv", "__pycache__", "dist", "build", ".venv"}


class ProjectDiscovery:
    """Discovers project structure, programming languages, and frameworks."""

    @staticmethod
    def inspect_repository(root_path: str) -> Dict[str, Any]:
        """Scan repository and extract architectural metadata."""
        root = Path(root_path)
        if not root.exists() or not root.is_dir():
            return {"success": False, "error": f"Invalid path: {root_path}"}

        languages_count: Dict[str, int] = {}
        detected_frameworks: List[str] = []
        dependencies: Dict[str, str] = {}
        total_files = 0

        # Scan files
        for current_root, dirs, files in os.walk(root):
            # Prune ignored directories
            dirs[:] = [d for d in dirs if d not in IGNORED_DIRS]

            for file in files:
                ext = os.path.splitext(file)[1].lower()
                if ext in LANGUAGE_EXTENSIONS:
                    lang = LANGUAGE_EXTENSIONS[ext]
                    languages_count[lang] = languages_count.get(lang, 0) + 1
                    total_files += 1

        # Check Node.js / React / Next.js
        pkg_json = root / "package.json"
        if pkg_json.exists():
            try:
                pkg_data = json.loads(pkg_json.read_text(encoding="utf-8"))
                deps = {**pkg_data.get("dependencies", {}), **pkg_data.get("devDependencies", {})}
                dependencies.update(deps)

                if "next" in deps:
                    detected_frameworks.append("Next.js")
                if "react" in deps:
                    detected_frameworks.append("React")
                if "express" in deps:
                    detected_frameworks.append("Express.js")
                if "tailwindcss" in deps:
                    detected_frameworks.append("Tailwind CSS")
                if "vue" in deps:
                    detected_frameworks.append("Vue.js")
            except Exception as e:
                logger.warning(f"Failed parsing package.json: {e}")

        # Check Python / FastAPI / Django / Flask
        req_txt = root / "requirements.txt"
        pyproject = root / "pyproject.toml"
        if req_txt.exists():
            try:
                content = req_txt.read_text(encoding="utf-8")
                if "fastapi" in content.lower():
                    detected_frameworks.append("FastAPI")
                if "django" in content.lower():
                    detected_frameworks.append("Django")
                if "flask" in content.lower():
                    detected_frameworks.append("Flask")
                if "langgraph" in content.lower():
                    detected_frameworks.append("LangGraph")
            except Exception:
                pass

        if pyproject.exists():
            detected_frameworks.append("Poetry / PyProject")

        # Check Rust / Cargo
        if (root / "Cargo.toml").exists():
            detected_frameworks.append("Cargo / Rust")

        # Check Go
        if (root / "go.mod").exists():
            detected_frameworks.append("Go Modules")

        # Discover real top-level folders, entry points, and test locations on disk.
        top_folders: List[str] = []
        try:
            for item in sorted(root.iterdir(), key=lambda p: p.name.lower()):
                if item.is_dir() and item.name not in IGNORED_DIRS and not item.name.startswith("."):
                    top_folders.append(item.name)
        except Exception:
            pass

        entry_candidates = [
            "package.json",
            "src/index.ts",
            "src/index.tsx",
            "src/main.ts",
            "src/main.tsx",
            "src/app/page.tsx",
            "src/app/layout.tsx",
            "index.html",
            "main.py",
            "app.py",
            "run.py",
            "app/main.py",
            "manage.py",
            "pyproject.toml",
            "requirements.txt",
            "Cargo.toml",
            "src/main.rs",
            "go.mod",
            "main.go",
            "frontend/package.json",
            "backend/main.py",
            "backend/app/main.py",
            "backend/package.json",
        ]
        entry_points = [rel for rel in entry_candidates if (root / rel).is_file()]

        test_locations: List[str] = []
        for current_root, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in IGNORED_DIRS]
            rel_dir = os.path.relpath(current_root, root).replace("\\", "/")
            depth = 0 if rel_dir == "." else rel_dir.count("/") + 1
            if depth > 3:
                dirs[:] = []
                continue
            dir_name = os.path.basename(current_root).lower()
            if rel_dir != "." and dir_name in {"tests", "test", "__tests__", "e2e", "spec"}:
                test_locations.append(rel_dir)
                continue
            for file in files:
                lower = file.lower()
                if (
                    lower.startswith("test_") and lower.endswith(".py")
                    or lower.endswith("_test.py")
                    or ".test." in lower
                    or ".spec." in lower
                    or lower.endswith("_test.go")
                ):
                    rel_file = file if rel_dir == "." else f"{rel_dir}/{file}"
                    test_locations.append(rel_file)
                    if len(test_locations) >= 40:
                        break
            if len(test_locations) >= 40:
                break

        sorted_languages = sorted(languages_count.items(), key=lambda x: x[1], reverse=True)

        return {
            "success": True,
            "root_path": str(root),
            "total_source_files": total_files,
            "folders": top_folders[:50],
            "entry_points": entry_points[:30],
            "test_locations": sorted(set(test_locations))[:40],
            "languages": [{"language": lang, "file_count": count} for lang, count in sorted_languages],
            "frameworks": sorted(set(detected_frameworks)),
            "dependencies_sample": list(dependencies.keys())[:30],
        }
