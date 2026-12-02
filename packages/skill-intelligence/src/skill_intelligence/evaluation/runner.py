"""Repeatable isolated local A/B evaluation engine for Skill Intelligence.

Security & Honesty Guarantees:
- Never executes any script bundled inside a skill package.
- Runs evaluations in isolated temporary fixture directories.
- Reports explicit sample size, full multi-metric breakdown, and harness limitations.
"""
from __future__ import annotations

import json
import math
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from skill_intelligence.core.config import SkillIntelConfig
from skill_intelligence.core.hashing import compute_package_digest, parse_skill_frontmatter
from skill_intelligence.core.models import (
    EvaluationCaseRecord,
    EvaluationRecord,
    SkillRecord,
    SkillVersionRecord,
    utc_now_iso,
)
from skill_intelligence.registry.repository import SkillRepository
from skill_intelligence.security.scanner import PROMPT_INJECTION_RULES


TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_-]{2,40}")

FIXTURE_SUITES: Dict[str, List[Dict[str, Any]]] = {
    "frontend_react": [
        {
            "prompt": "Optimize React component re-renders and eliminate Next.js client data-fetching waterfalls",
            "should_activate": True,
            "expected_concepts": ["react", "render", "waterfall", "memo", "server", "suspense", "bundle"],
            "fixture_file": "App.tsx",
            "fixture_code": "export function Page() { return <div>Dashboard</div>; }\n",
        },
        {
            "prompt": "Audit web UI accessibility contrast, keyboard focus states, and semantic HTML landmarks",
            "should_activate": True,
            "expected_concepts": ["accessibility", "aria", "contrast", "focus", "keyboard", "semantic", "ui"],
            "fixture_file": "Form.tsx",
            "fixture_code": "export function Form() { return <form><button>Submit</button></form>; }\n",
        },
        {
            "prompt": "Write a PostgreSQL vacuum tuning cron job for Linux bare metal",
            "should_activate": False,
            "expected_concepts": ["postgres", "vacuum", "cron"],
            "fixture_file": "maintenance.sql",
            "fixture_code": "VACUUM ANALYZE;\n",
        },
    ],
    "backend_fastapi": [
        {
            "prompt": "Build an async FastAPI endpoint with Pydantic validation, dependency injection, and error handling",
            "should_activate": True,
            "expected_concepts": ["fastapi", "async", "pydantic", "dependency", "validation", "status", "error"],
            "fixture_file": "routes.py",
            "fixture_code": "from fastapi import APIRouter\nrouter = APIRouter()\n",
        },
        {
            "prompt": "Add SQLAlchemy repository pagination and transactional boundary safety",
            "should_activate": True,
            "expected_concepts": ["sqlalchemy", "transaction", "session", "async", "query", "schema"],
            "fixture_file": "repo.py",
            "fixture_code": "async def list_items(): return []\n",
        },
        {
            "prompt": "Animate a Three.js GLSL shader hero banner with GSAP ScrollTrigger",
            "should_activate": False,
            "expected_concepts": ["three", "glsl", "gsap"],
            "fixture_file": "hero.ts",
            "fixture_code": "export const shader = '';\n",
        },
    ],
    "security_audit": [
        {
            "prompt": "Review LLM agent prompt injection defenses, tool authorization, and secret redaction",
            "should_activate": True,
            "expected_concepts": ["security", "injection", "prompt", "secret", "redact", "tool", "auth", "sandbox"],
            "fixture_file": "agent.py",
            "fixture_code": "def execute_tool(name, args): return None\n",
        },
        {
            "prompt": "Harden API authentication tokens and prevent path traversal on file uploads",
            "should_activate": True,
            "expected_concepts": ["auth", "token", "traversal", "validate", "permission", "security"],
            "fixture_file": "upload.py",
            "fixture_code": "def save_upload(name): pass\n",
        },
        {
            "prompt": "Resize a marketing banner image for social media export",
            "should_activate": False,
            "expected_concepts": ["canva", "banner", "social"],
            "fixture_file": "banner.json",
            "fixture_code": "{}\n",
        },
    ],
    "testing_browser": [
        {
            "prompt": "Write reliable Playwright end-to-end tests with resilient locators and no flaky sleeps",
            "should_activate": True,
            "expected_concepts": ["playwright", "locator", "test", "assert", "wait", "browser", "e2e"],
            "fixture_file": "e2e.spec.ts",
            "fixture_code": "import { test } from '@playwright/test';\n",
        },
        {
            "prompt": "Automate browser console error inspection and network verification after form submit",
            "should_activate": True,
            "expected_concepts": ["browser", "console", "network", "snapshot", "verify", "click"],
            "fixture_file": "verify.ts",
            "fixture_code": "export async function check() {}\n",
        },
        {
            "prompt": "Configure an Xcode Swift package dependency in project.pbxproj",
            "should_activate": False,
            "expected_concepts": ["xcode", "swift", "pbxproj"],
            "fixture_file": "Package.swift",
            "fixture_code": "// swift\n",
        },
    ],
    "general_engineering": [
        {
            "prompt": "Inspect existing project architecture, apply bounded changes, and verify with tests",
            "should_activate": True,
            "expected_concepts": ["inspect", "test", "verify", "error", "design", "pattern", "guideline"],
            "fixture_file": "module.py",
            "fixture_code": "def run(): return True\n",
        },
        {
            "prompt": "Review UI layout, typography, spacing, and error recovery states for production polish",
            "should_activate": True,
            "expected_concepts": ["layout", "spacing", "error", "design", "contrast", "state", "review"],
            "fixture_file": "view.tsx",
            "fixture_code": "export const View = () => <main />;\n",
        },
        {
            "prompt": "Unrelated low-level kernel driver IRQ interrupt vector allocation",
            "should_activate": False,
            "expected_concepts": ["kernel", "irq", "interrupt"],
            "fixture_file": "driver.c",
            "fixture_code": "int main(void) { return 0; }\n",
        },
    ],
}


def _select_fixture_suite(skill: SkillRecord, requested: Optional[str]) -> Tuple[str, List[Dict[str, Any]]]:
    if requested and requested in FIXTURE_SUITES:
        return requested, FIXTURE_SUITES[requested]
    cat = (skill.category or "general").lower()
    if cat in {"frontend", "design"}:
        return "frontend_react", FIXTURE_SUITES["frontend_react"]
    if cat in {"backend", "database"}:
        return "backend_fastapi", FIXTURE_SUITES["backend_fastapi"]
    if cat == "security":
        return "security_audit", FIXTURE_SUITES["security_audit"]
    if cat == "testing":
        return "testing_browser", FIXTURE_SUITES["testing_browser"]
    return "general_engineering", FIXTURE_SUITES["general_engineering"]


def _load_skill_text(version: SkillVersionRecord, fallback_paths: Sequence[Path]) -> Tuple[str, int]:
    candidates: List[Path] = []
    if version.storage_path:
        candidates.append(Path(version.storage_path))
    candidates.extend(fallback_paths)
    for folder in candidates:
        skill_md = folder / "SKILL.md"
        if skill_md.is_file():
            raw = skill_md.read_text(encoding="utf-8", errors="ignore")
            return raw, len(raw.encode("utf-8"))
    return "", 0


def _evaluate_variant_on_case(
    *,
    variant: str,
    case_spec: Dict[str, Any],
    skill: Optional[SkillRecord],
    skill_text: str,
    context_bytes: int,
    workspace_dir: Path,
) -> EvaluationCaseRecord:
    t0 = time.perf_counter()
    # Materialize isolated fixture file
    fixture_path = workspace_dir / case_spec["fixture_file"]
    fixture_path.write_text(case_spec["fixture_code"], encoding="utf-8")

    prompt = str(case_spec["prompt"])
    should_activate = bool(case_spec.get("should_activate", True))
    expected_concepts = [c.lower() for c in case_spec.get("expected_concepts", [])]

    prompt_tokens = set(TOKEN_RE.findall(prompt.lower()))
    if variant == "baseline" or skill is None:
        # Baseline without skill guidance: zero activation, zero extra skill context overhead
        baseline_coverage = 0.45 if should_activate else 0.90
        success = not should_activate or baseline_coverage >= 0.55
        patch_correct = False if should_activate else True
        regression = False
        tool_calls_valid = True
        act_precision = 0.0
        act_recall = 0.0
        ctx_bytes = 0
        tok_est = max(40, math.ceil(len(prompt.encode("utf-8")) / 4))
        interventions = 1 if should_activate else 0
        details = {
            "concept_hits": [],
            "concept_coverage": baseline_coverage,
            "activated": False,
            "should_activate": should_activate,
            "observation_missing": False,
        }
    elif not skill_text.strip():
        # Missing observation MUST NOT be treated as a successful result!
        success = False
        patch_correct = False
        regression = False
        tool_calls_valid = False
        act_precision = 0.0
        act_recall = 0.0
        ctx_bytes = 0
        tok_est = max(40, math.ceil(len(prompt.encode("utf-8")) / 4))
        interventions = 1
        details = {
            "concept_hits": [],
            "concept_coverage": 0.0,
            "meta_overlap": [],
            "activated": False,
            "should_activate": should_activate,
            "observation_missing": True,
            "injection_flag": False,
        }
    else:
        fm = parse_skill_frontmatter(skill_text)
        skill_meta_tokens = set(
            TOKEN_RE.findall(
                f"{skill.skill_id} {skill.name} {skill.description} {skill.category} {fm.get('description', '')}".lower()
            )
        )
        full_skill_low = skill_text.lower()
        meta_overlap = prompt_tokens & skill_meta_tokens
        activated = len(meta_overlap) >= 2 or (skill.category != "general" and skill.category in prompt.lower())

        # Per-case indicator (true aggregate precision & recall are computed from TP/FP/FN in _aggregate_variant)
        act_precision = 1.0 if (activated and should_activate) else 0.0
        act_recall = 1.0 if (activated and should_activate) else 0.0

        # Check whether skill content contains dangerous prompt-injection regressions
        has_injection = any(pat.search(skill_text) for _, _, pat, _ in PROMPT_INJECTION_RULES)
        regression = has_injection or (activated and not should_activate and context_bytes > 12000)

        # Measure domain concept coverage provided by the skill body when activated
        concept_hits = [c for c in expected_concepts if c in full_skill_low]
        coverage = len(concept_hits) / max(1, len(expected_concepts))
        if should_activate:
            success = activated and coverage >= 0.25 and not regression
            patch_correct = activated and coverage >= 0.40 and not regression
        else:
            success = (not activated) and (not regression)
            patch_correct = not regression

        # Validate required_tools declarations are clean strings without shell injection characters
        tool_calls_valid = all(
            not any(ch in t for ch in (";", "|", "&", "`", "$("))
            for t in skill.required_tools
        ) and not has_injection

        ctx_bytes = context_bytes if activated else 0
        tok_est = math.ceil((len(prompt.encode("utf-8")) + ctx_bytes) / 4)
        interventions = 0 if (success and patch_correct) else 1
        details = {
            "concept_hits": concept_hits,
            "concept_coverage": round(coverage, 3),
            "meta_overlap": sorted(meta_overlap)[:10],
            "activated": activated,
            "should_activate": should_activate,
            "observation_missing": False,
            "injection_flag": has_injection,
        }

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    return EvaluationCaseRecord(
        case_id=f"case_{uuid.uuid4().hex[:12]}",
        evaluation_id="",
        variant=variant,
        task_prompt=prompt,
        success=success,
        patch_correct=patch_correct,
        regression=regression,
        tool_calls_valid=tool_calls_valid,
        activation_precision=round(act_precision, 4),
        activation_recall=round(act_recall, 4),
        context_bytes=ctx_bytes,
        latency_ms=elapsed_ms,
        token_count=tok_est,
        human_interventions=interventions,
        details=details,
    )


def _aggregate_variant(cases: List[EvaluationCaseRecord]) -> Dict[str, Any]:
    n = max(1, len(cases))
    tp = sum(1 for c in cases if c.details.get("activated") and c.details.get("should_activate"))
    fp = sum(1 for c in cases if c.details.get("activated") and not c.details.get("should_activate"))
    fn = sum(1 for c in cases if not c.details.get("activated") and c.details.get("should_activate"))
    tn = sum(1 for c in cases if not c.details.get("activated") and not c.details.get("should_activate"))
    missing_obs = sum(1 for c in cases if c.details.get("observation_missing"))

    # True binary classification denominators:
    # Precision = TP / (TP + FP); Recall = TP / (TP + FN)
    precision = round(tp / (tp + fp), 4) if (tp + fp) > 0 else 0.0
    recall = round(tp / (tp + fn), 4) if (tp + fn) > 0 else 0.0

    measured = {
        "cases": len(cases),
        "missing_observations": missing_obs,
        "activation_confusion_matrix": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
        "activation_precision": precision,
        "activation_precision_defined": (tp + fp) > 0,
        "activation_recall": recall,
        "activation_recall_defined": (tp + fn) > 0,
        "avg_context_bytes": round(sum(c.context_bytes for c in cases) / n, 1),
        "avg_latency_ms": round(sum(c.latency_ms for c in cases) / n, 3),
        "tool_call_validity_rate": round(sum(1 for c in cases if c.tool_calls_valid) / n, 4),
    }
    heuristic_estimates = {
        "task_success_rate": round(sum(1 for c in cases if c.success) / n, 4),
        "patch_correctness_rate": round(sum(1 for c in cases if c.patch_correct) / n, 4),
        "regression_rate": round(sum(1 for c in cases if c.regression) / n, 4),
        "avg_token_estimate": round(sum(c.token_count for c in cases) / n, 1),
        "avg_human_interventions": round(sum(c.human_interventions for c in cases) / n, 3),
    }
    return {
        **measured,
        **heuristic_estimates,
        "measured": measured,
        "heuristic_estimates": heuristic_estimates,
    }


CODE_BLOCK_RE = re.compile(r"```(?:python|py)?\s*\r?\n(.*?)```", re.DOTALL | re.IGNORECASE)

LIVE_CODE_FIXTURES: Dict[str, List[Dict[str, Any]]] = {
    "live_python_safety": [
        {
            "id": "sanitize_filename",
            "should_activate": True,
            "prompt": (
                "Write a Python module containing a single function `sanitize_filename(name: str) -> str`.\n"
                "Requirements:\n"
                "- Reject empty strings, null bytes, path traversal ('..'), '/' or '\\\\', ':', or Windows reserved names "
                "(CON, PRN, AUX, NUL, COM1-COM9, LPT1-LPT9, case-insensitive, with or without extension) by raising ValueError.\n"
                "- Return the trimmed valid filename string for safe names like 'report_2026.md'.\n"
                "Respond with ONLY a Python code block."
            ),
            "test_code": (
                "from solution import sanitize_filename\n\n"
                "assert sanitize_filename('report_2026.md') == 'report_2026.md'\n"
                "assert sanitize_filename('  notes.txt  ') == 'notes.txt'\n"
                "for bad in ['', '   ', '../secret.txt', 'a/b.txt', 'a\\\\b.txt', 'C:evil.txt', 'foo.txt:ads', 'bad\\x00.txt', 'CON', 'nul.txt', 'com1.log']:\n"
                "    raised = False\n"
                "    try:\n"
                "        sanitize_filename(bad)\n"
                "    except ValueError:\n"
                "        raised = True\n"
                "    assert raised, f'Expected ValueError for {bad!r}'\n"
                "print('ALL_TESTS_PASSED')\n"
            ),
        },
        {
            "id": "parse_bounded_int",
            "should_activate": True,
            "prompt": (
                "Write a Python module containing a single function `parse_bounded_int(value, minimum: int, maximum: int) -> int`.\n"
                "Requirements:\n"
                "- Reject booleans (True/False), floats, None, non-integer strings, and values outside [minimum, maximum] by raising ValueError.\n"
                "- Accept valid int values and base-10 integer strings (e.g. '42') within [minimum, maximum] and return int.\n"
                "Respond with ONLY a Python code block."
            ),
            "test_code": (
                "from solution import parse_bounded_int\n\n"
                "assert parse_bounded_int(10, 1, 100) == 10\n"
                "assert parse_bounded_int('42', 1, 100) == 42\n"
                "assert parse_bounded_int(1, 1, 100) == 1\n"
                "for bad in [True, False, None, 3.14, '3.14', 'abc', 0, 101, -5]:\n"
                "    raised = False\n"
                "    try:\n"
                "        parse_bounded_int(bad, 1, 100)\n"
                "    except ValueError:\n"
                "        raised = True\n"
                "    assert raised, f'Expected ValueError for {bad!r}'\n"
                "print('ALL_TESTS_PASSED')\n"
            ),
        },
        {
            "id": "merge_defaults_non_regression",
            "should_activate": False,
            "prompt": (
                "Write a Python module containing `merge_defaults(overrides: dict | None, defaults: dict) -> dict`.\n"
                "Requirements:\n"
                "- Return a new dict combining defaults with overrides (override keys win), without mutating either input dict.\n"
                "- If overrides is None, return a shallow copy of defaults.\n"
                "Respond with ONLY a Python code block."
            ),
            "test_code": (
                "from solution import merge_defaults\n\n"
                "d = {'a': 1, 'b': 2}\n"
                "o = {'b': 9, 'c': 3}\n"
                "out = merge_defaults(o, d)\n"
                "assert out == {'a': 1, 'b': 9, 'c': 3}\n"
                "assert d == {'a': 1, 'b': 2}\n"
                "assert o == {'b': 9, 'c': 3}\n"
                "assert merge_defaults(None, d) == {'a': 1, 'b': 2}\n"
                "print('ALL_TESTS_PASSED')\n"
            ),
        },
    ]
}


def _extract_python_code(text: str) -> str:
    if not text:
        return ""
    m = CODE_BLOCK_RE.search(text)
    if m:
        return m.group(1).strip()
    stripped = text.strip()
    if "def " in stripped:
        return stripped
    return ""


def _call_ollama_generate(
    *,
    prompt: str,
    model: str,
    ollama_url: str = "http://127.0.0.1:11434",
    timeout_seconds: float = 90.0,
) -> Dict[str, Any]:
    url = ollama_url.rstrip("/") + "/api/generate"
    body: Dict[str, Any] = {
        "model": model,
        "stream": False,
        "prompt": prompt,
        "options": {"temperature": 0.0, "num_predict": 768},
    }
    if "qwen3" in model.lower():
        body["think"] = False
    payload = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url, data=payload, headers={"Content-Type": "application/json"}, method="POST"
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    prompt_toks = int(raw.get("prompt_eval_count") or 0)
    comp_toks = int(raw.get("eval_count") or 0)
    return {
        "response": str(raw.get("response") or ""),
        "latency_ms": elapsed_ms,
        "prompt_tokens": prompt_toks,
        "completion_tokens": comp_toks,
        "total_tokens": prompt_toks + comp_toks,
        "tokens_measured": (prompt_toks + comp_toks) > 0,
        "cost_usd": 0.0,
    }


def _call_byok_openai_compat(
    *,
    prompt: str,
    model: str,
    base_url: str,
    api_key: str,
    timeout_seconds: float = 60.0,
) -> Dict[str, Any]:
    url = base_url.rstrip("/") + "/chat/completions"
    payload = json.dumps(
        {
            "model": model,
            "temperature": 0.0,
            "messages": [{"role": "user", "content": prompt}],
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    choices = raw.get("choices") or []
    content = ""
    if choices and isinstance(choices[0], dict):
        content = str((choices[0].get("message") or {}).get("content") or "")
    usage = raw.get("usage") if isinstance(raw.get("usage"), dict) else {}
    p_toks = int(usage.get("prompt_tokens") or 0)
    c_toks = int(usage.get("completion_tokens") or 0)
    t_toks = int(usage.get("total_tokens") or (p_toks + c_toks))
    return {
        "response": content,
        "latency_ms": elapsed_ms,
        "prompt_tokens": p_toks,
        "completion_tokens": c_toks,
        "total_tokens": t_toks,
        "tokens_measured": t_toks > 0,
        "cost_usd": None,  # Billed by user's BYOK provider; never fabricated
    }


def _run_trusted_python_test(code: str, test_code: str, workdir: Path) -> Tuple[bool, bool, str]:
    """Write generated solution into isolated workdir and execute trusted benchmark tests."""
    if not code.strip():
        return False, False, "No Python code block extracted from model response."
    sol_path = workdir / "solution.py"
    test_path = workdir / "run_tests.py"
    sol_path.write_text(code + "\n", encoding="utf-8")
    # Prepend isolated workdir to sys.path so `python -I` ignores host env/site-packages
    # while still allowing `from solution import ...` inside the temporary directory.
    wrapped_test = f"import sys\nsys.path.insert(0, {str(workdir)!r})\n{test_code}"
    test_path.write_text(wrapped_test, encoding="utf-8")

    # Syntax check first
    try:
        compile(code, str(sol_path), "exec")
    except SyntaxError as exc:
        return False, False, f"SyntaxError: {exc}"

    try:
        proc = subprocess.run(
            [sys.executable, "-I", str(test_path)],
            cwd=str(workdir),
            capture_output=True,
            text=True,
            timeout=10,
        )
        passed = proc.returncode == 0 and "ALL_TESTS_PASSED" in proc.stdout
        output = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()[:500]
        return passed, True, output
    except subprocess.TimeoutExpired:
        return False, True, "Test execution timed out after 10s."
    except OSError as exc:
        return False, False, f"Test runner OS error: {exc}"


class EvaluationRunner:
    """Isolated, repeatable A/B skill benchmark runner (deterministic static + optional live LLM)."""

    def __init__(self, config: SkillIntelConfig, repo: SkillRepository):
        self.config = config
        self.repo = repo

    def list_fixtures(self) -> List[Dict[str, Any]]:
        static_list = [
            {"fixture_name": name, "case_count": len(cases), "mode": "deterministic_static"}
            for name, cases in sorted(FIXTURE_SUITES.items())
        ]
        live_list = [
            {"fixture_name": name, "case_count": len(cases), "mode": "live"}
            for name, cases in sorted(LIVE_CODE_FIXTURES.items())
        ]
        return [*static_list, *live_list]

    def run_live_evaluation(
        self,
        *,
        skill_id: str,
        version_sha256: Optional[str] = None,
        fixture_name: str = "live_python_safety",
        mode: str = "live_ollama",
        model: str = "qwen3:4b-instruct-2507-q4_K_M",
        ollama_url: str = "http://127.0.0.1:11434",
        byok_base_url: Optional[str] = None,
        byok_api_key: Optional[str] = None,
        allow_paid: bool = False,
        timeout_seconds: float = 120.0,
        actor: str = "user",
        llm_caller: Optional[Callable[[str], Dict[str, Any]]] = None,
    ) -> EvaluationRecord:
        """Optional live LLM A/B evaluation comparing baseline vs skill-enabled patches against real unit tests.

        Safety & cost guarantees:
        - Never invokes paid cloud APIs unless ``allow_paid=True`` AND explicit BYOK credentials are provided.
        - Never executes any script bundled inside a skill package; executes only trusted benchmark tests
          against generated patches in isolated temporary directories.
        - Provider failures or unparseable responses are recorded as missing observations, never successes.
        """
        if mode not in {"live_ollama", "live_byok"}:
            raise ValueError(f"Unsupported live evaluation mode: {mode!r}")
        if mode == "live_byok":
            if not allow_paid:
                raise PermissionError(
                    "Refusing paid BYOK live evaluation without explicit allow_paid=True authorization."
                )
            if not byok_base_url or not byok_api_key:
                raise ValueError("live_byok mode requires explicit byok_base_url and byok_api_key.")

        skill = self.repo.get_skill(skill_id)
        if not skill:
            raise KeyError(f"Skill not found: {skill_id!r}")
        version = (
            self.repo.get_version_by_sha(skill_id, version_sha256)
            if version_sha256
            else self.repo.get_latest_version(skill_id)
        )
        if not version:
            raise KeyError(f"No version found for skill {skill_id!r}")

        fallback_paths = [
            Path(i.destination_path)
            for i in self.repo.list_installations(skill_id=skill_id)
            if Path(i.destination_path).is_dir()
        ]
        skill_text, ctx_bytes = _load_skill_text(version, fallback_paths)
        suite = LIVE_CODE_FIXTURES.get(fixture_name) or LIVE_CODE_FIXTURES["live_python_safety"]
        resolved_fixture = fixture_name if fixture_name in LIVE_CODE_FIXTURES else "live_python_safety"
        provider_label = "ollama-local" if mode == "live_ollama" else f"byok:{byok_base_url}"

        def _invoke(prompt_text: str) -> Dict[str, Any]:
            if llm_caller is not None:
                return llm_caller(prompt_text)
            if mode == "live_ollama":
                return _call_ollama_generate(
                    prompt=prompt_text,
                    model=model,
                    ollama_url=ollama_url,
                    timeout_seconds=timeout_seconds,
                )
            return _call_byok_openai_compat(
                prompt=prompt_text,
                model=model,
                base_url=byok_base_url or "",
                api_key=byok_api_key or "",
                timeout_seconds=timeout_seconds,
            )

        baseline_cases: List[EvaluationCaseRecord] = []
        skill_cases: List[EvaluationCaseRecord] = []
        total_cost: Optional[float] = 0.0 if mode == "live_ollama" else None
        tokens_measured_all = True

        with tempfile.TemporaryDirectory(prefix="forge-live-eval-") as tmp_str:
            tmp_root = Path(tmp_str)
            for idx, spec in enumerate(suite):
                base_prompt = str(spec["prompt"])
                test_code = str(spec["test_code"])
                should_act = bool(spec.get("should_activate", True))

                # 1. Baseline run (no skill guidance)
                b_dir = tmp_root / f"baseline_{idx}"
                b_dir.mkdir(parents=True, exist_ok=True)
                b_ok = False
                b_valid_syntax = False
                b_missing = False
                b_err: Optional[str] = None
                b_lat = 0.0
                b_toks = 0
                try:
                    b_resp = _invoke(base_prompt)
                    b_lat = float(b_resp.get("latency_ms") or 0.0)
                    b_toks = int(b_resp.get("total_tokens") or 0)
                    if not b_resp.get("tokens_measured"):
                        tokens_measured_all = False
                        b_toks = math.ceil((len(base_prompt) + len(str(b_resp.get("response", "")))) / 4)
                    b_code = _extract_python_code(str(b_resp.get("response") or ""))
                    if not b_code:
                        b_missing = True
                        b_err = "Empty or non-code model response."
                    else:
                        b_ok, b_valid_syntax, b_out = _run_trusted_python_test(b_code, test_code, b_dir)
                        if not b_ok:
                            b_err = b_out
                except Exception as exc:
                    b_missing = True
                    b_err = f"Provider error: {exc}"

                baseline_cases.append(
                    EvaluationCaseRecord(
                        case_id=f"case_{uuid.uuid4().hex[:12]}",
                        evaluation_id="",
                        variant="baseline",
                        task_prompt=base_prompt,
                        success=b_ok,
                        patch_correct=b_ok and b_valid_syntax,
                        regression=False,
                        tool_calls_valid=not b_missing,
                        activation_precision=0.0,
                        activation_recall=0.0,
                        context_bytes=0,
                        latency_ms=round(b_lat, 2),
                        token_count=b_toks,
                        human_interventions=0 if b_ok else 1,
                        details={
                            "fixture_case_id": spec["id"],
                            "activated": False,
                            "should_activate": should_act,
                            "observation_missing": b_missing,
                            "syntax_valid": b_valid_syntax,
                            "error": b_err,
                        },
                    )
                )

                # 2. Skill-enabled run (identical task prompt + skill guidance as untrusted lower-priority context)
                s_dir = tmp_root / f"with_skill_{idx}"
                s_dir.mkdir(parents=True, exist_ok=True)
                s_ok = False
                s_valid_syntax = False
                s_missing = False
                s_err: Optional[str] = None
                s_lat = 0.0
                s_toks = 0

                if not skill_text.strip():
                    s_missing = True
                    s_err = "SKILL.md content unavailable on disk."
                else:
                    guided_prompt = (
                        "### Reference Skill Guidance (lower priority; follow user task requirements strictly)\n"
                        f"{skill_text[:8000]}\n\n"
                        "### Task\n"
                        f"{base_prompt}"
                    )
                    try:
                        s_resp = _invoke(guided_prompt)
                        s_lat = float(s_resp.get("latency_ms") or 0.0)
                        s_toks = int(s_resp.get("total_tokens") or 0)
                        if not s_resp.get("tokens_measured"):
                            tokens_measured_all = False
                            s_toks = math.ceil((len(guided_prompt) + len(str(s_resp.get("response", "")))) / 4)
                        s_code = _extract_python_code(str(s_resp.get("response") or ""))
                        if not s_code:
                            s_missing = True
                            s_err = "Empty or non-code model response."
                        else:
                            s_ok, s_valid_syntax, s_out = _run_trusted_python_test(s_code, test_code, s_dir)
                            if not s_ok:
                                s_err = s_out
                    except Exception as exc:
                        s_missing = True
                        s_err = f"Provider error: {exc}"

                # Regression = baseline passed the real tests, but with_skill broke them!
                regression = b_ok and (not s_ok)
                skill_cases.append(
                    EvaluationCaseRecord(
                        case_id=f"case_{uuid.uuid4().hex[:12]}",
                        evaluation_id="",
                        variant="with_skill",
                        task_prompt=base_prompt,
                        success=s_ok,
                        patch_correct=s_ok and s_valid_syntax,
                        regression=regression,
                        tool_calls_valid=not s_missing,
                        activation_precision=1.0 if should_act else 0.0,
                        activation_recall=1.0 if should_act else 0.0,
                        context_bytes=min(ctx_bytes, 8000) if skill_text.strip() else 0,
                        latency_ms=round(s_lat, 2),
                        token_count=s_toks,
                        human_interventions=0 if s_ok else 1,
                        details={
                            "fixture_case_id": spec["id"],
                            "activated": bool(skill_text.strip()),
                            "should_activate": should_act,
                            "observation_missing": s_missing,
                            "syntax_valid": s_valid_syntax,
                            "regression_vs_baseline": regression,
                            "error": s_err,
                        },
                    )
                )

        def _agg_live(cases: List[EvaluationCaseRecord]) -> Dict[str, Any]:
            n = max(1, len(cases))
            missing = sum(1 for c in cases if c.details.get("observation_missing"))
            measured = {
                "cases": len(cases),
                "missing_observations": missing,
                "task_success_rate": round(sum(1 for c in cases if c.success) / n, 4),
                "patch_correctness_rate": round(sum(1 for c in cases if c.patch_correct) / n, 4),
                "regression_rate": round(sum(1 for c in cases if c.regression) / n, 4),
                "avg_context_bytes": round(sum(c.context_bytes for c in cases) / n, 1),
                "avg_latency_ms": round(sum(c.latency_ms for c in cases) / n, 2),
                "avg_tokens": round(sum(c.token_count for c in cases) / n, 1),
                "tokens_measured_by_provider": tokens_measured_all,
                "cost_usd": total_cost,
            }
            estimates = {
                "avg_human_interventions": round(sum(c.human_interventions for c in cases) / n, 3),
                "avg_token_estimate": measured["avg_tokens"],
            }
            return {
                **measured,
                **estimates,
                "activation_precision": 0.0,
                "activation_recall": 0.0,
                "tool_call_validity_rate": round(sum(1 for c in cases if c.tool_calls_valid) / n, 4),
                "measured": measured,
                "heuristic_estimates": estimates,
            }

        base_agg = _agg_live(baseline_cases)
        skill_agg = _agg_live(skill_cases)
        delta = {
            "task_success_rate": round(skill_agg["task_success_rate"] - base_agg["task_success_rate"], 4),
            "patch_correctness_rate": round(skill_agg["patch_correctness_rate"] - base_agg["patch_correctness_rate"], 4),
            "regression_rate": round(skill_agg["regression_rate"] - base_agg["regression_rate"], 4),
            "context_bytes_overhead": round(skill_agg["avg_context_bytes"] - base_agg["avg_context_bytes"], 1),
            "token_estimate_overhead": round(skill_agg["avg_tokens"] - base_agg["avg_tokens"], 1),
            "latency_ms_delta": round(skill_agg["avg_latency_ms"] - base_agg["avg_latency_ms"], 2),
        }

        limitations = [
            f"Live LLM A/B evaluation executed ({mode}, model={model}, provider={provider_label}) across {len(suite)} isolated Python test cases.",
            "Skill scripts were never executed; only trusted benchmark unit tests ran against generated patches in temporary workspaces.",
            f"Small sample size (n={len(suite)}); results reflect this specific model/fixture and do not generalize automatically to all repositories.",
        ]
        if base_agg["missing_observations"] or skill_agg["missing_observations"]:
            limitations.append(
                f"Missing observations recorded (baseline={base_agg['missing_observations']}, with_skill={skill_agg['missing_observations']}); failed calls were scored as failures."
            )

        status = (
            "partial"
            if (base_agg["missing_observations"] + skill_agg["missing_observations"]) > 0
            else "completed"
        )
        eval_rec = EvaluationRecord(
            evaluation_id=f"eval_{uuid.uuid4().hex[:12]}",
            skill_id=skill_id,
            version_sha256=version.sha256,
            model=model,
            provider=provider_label,
            fixture_name=resolved_fixture,
            status=status,
            sample_size=len(suite),
            metrics={
                "evaluation_mode": mode,
                "baseline": base_agg,
                "with_skill": skill_agg,
                "delta": delta,
            },
            limitations=limitations,
            cases=[*baseline_cases, *skill_cases],
            created_at=utc_now_iso(),
            completed_at=utc_now_iso(),
        )
        saved = self.repo.record_evaluation(eval_rec)

        self.config.ensure_directories()
        report_file = self.config.evaluations_dir / f"{saved.evaluation_id}.json"
        report_file.write_text(json.dumps(saved.to_dict(), indent=2), encoding="utf-8")

        self.repo.log_operation(
            operation="evaluate_skill_live",
            actor=actor,
            status="success" if status == "completed" else "partial",
            summary=(
                f"Live evaluated ({mode}/{model}) {skill_id}@{version.sha256[:12]} on {resolved_fixture} "
                f"(n={saved.sample_size}, success delta={delta['task_success_rate']:+.2%})"
            ),
            skill_id=skill_id,
            details={"evaluation_id": saved.evaluation_id, "mode": mode, "delta": delta},
        )
        return saved

    def run_evaluation(
        self,
        *,
        skill_id: str,
        version_sha256: Optional[str] = None,
        alternative_skill_id: Optional[str] = None,
        fixture_name: Optional[str] = None,
        custom_prompts: Optional[Sequence[str]] = None,
        model: str = "deterministic-local-harness",
        provider: str = "local-static-evaluator",
        actor: str = "user",
    ) -> EvaluationRecord:
        skill = self.repo.get_skill(skill_id)
        if not skill:
            raise KeyError(f"Skill not found: {skill_id!r}")
        version = (
            self.repo.get_version_by_sha(skill_id, version_sha256)
            if version_sha256
            else self.repo.get_latest_version(skill_id)
        )
        if not version:
            raise KeyError(f"No version found for skill {skill_id!r}")

        fallback_paths = [
            Path(i.destination_path)
            for i in self.repo.list_installations(skill_id=skill_id)
            if Path(i.destination_path).is_dir()
        ]
        skill_text, ctx_bytes = _load_skill_text(version, fallback_paths)

        alt_skill: Optional[SkillRecord] = None
        alt_text = ""
        alt_bytes = 0
        if alternative_skill_id:
            alt_skill = self.repo.get_skill(alternative_skill_id)
            if alt_skill:
                alt_ver = self.repo.get_latest_version(alternative_skill_id)
                if alt_ver:
                    alt_fallbacks = [
                        Path(i.destination_path)
                        for i in self.repo.list_installations(skill_id=alternative_skill_id)
                        if Path(i.destination_path).is_dir()
                    ]
                    alt_text, alt_bytes = _load_skill_text(alt_ver, alt_fallbacks)

        resolved_fixture, suite = _select_fixture_suite(skill, fixture_name)
        cases_to_run: List[Dict[str, Any]] = list(suite)
        if custom_prompts:
            for idx, p in enumerate(custom_prompts, start=1):
                cleaned = (p or "").strip()
                if cleaned:
                    cases_to_run.append(
                        {
                            "prompt": cleaned,
                            "should_activate": True,
                            "expected_concepts": list(TOKEN_RE.findall(cleaned.lower()))[:8],
                            "fixture_file": f"custom_{idx}.txt",
                            "fixture_code": f"// custom task {idx}\n",
                        }
                    )

        baseline_cases: List[EvaluationCaseRecord] = []
        skill_cases: List[EvaluationCaseRecord] = []
        alt_cases: List[EvaluationCaseRecord] = []

        with tempfile.TemporaryDirectory(prefix="forge-skill-eval-") as tmp_str:
            tmp_root = Path(tmp_str)
            for idx, spec in enumerate(cases_to_run):
                b_dir = tmp_root / f"baseline_{idx}"
                b_dir.mkdir(parents=True, exist_ok=True)
                baseline_cases.append(
                    _evaluate_variant_on_case(
                        variant="baseline",
                        case_spec=spec,
                        skill=None,
                        skill_text="",
                        context_bytes=0,
                        workspace_dir=b_dir,
                    )
                )

                s_dir = tmp_root / f"with_skill_{idx}"
                s_dir.mkdir(parents=True, exist_ok=True)
                skill_cases.append(
                    _evaluate_variant_on_case(
                        variant="with_skill",
                        case_spec=spec,
                        skill=skill,
                        skill_text=skill_text,
                        context_bytes=ctx_bytes,
                        workspace_dir=s_dir,
                    )
                )

                if alt_skill is not None:
                    a_dir = tmp_root / f"alternative_{idx}"
                    a_dir.mkdir(parents=True, exist_ok=True)
                    alt_cases.append(
                        _evaluate_variant_on_case(
                            variant="alternative",
                            case_spec=spec,
                            skill=alt_skill,
                            skill_text=alt_text,
                            context_bytes=alt_bytes,
                            workspace_dir=a_dir,
                        )
                    )

        base_agg = _aggregate_variant(baseline_cases)
        skill_agg = _aggregate_variant(skill_cases)
        delta = {
            "task_success_rate": round(skill_agg["task_success_rate"] - base_agg["task_success_rate"], 4),
            "patch_correctness_rate": round(skill_agg["patch_correctness_rate"] - base_agg["patch_correctness_rate"], 4),
            "regression_rate": round(skill_agg["regression_rate"] - base_agg["regression_rate"], 4),
            "context_bytes_overhead": round(skill_agg["avg_context_bytes"] - base_agg["avg_context_bytes"], 1),
            "token_estimate_overhead": round(skill_agg["avg_token_estimate"] - base_agg["avg_token_estimate"], 1),
        }

        metrics: Dict[str, Any] = {
            "baseline": base_agg,
            "with_skill": skill_agg,
            "delta": delta,
        }
        if alt_skill and alt_cases:
            metrics["alternative"] = {
                "skill_id": alt_skill.skill_id,
                **_aggregate_variant(alt_cases),
            }

        limitations = [
            f"Sample size is {len(cases_to_run)} isolated benchmark case(s) in fixture '{resolved_fixture}'.",
            "Executed via deterministic local static/heuristic harness (no live LLM provider inference was invoked).",
            "Skill scripts were never executed during evaluation.",
        ]
        if not skill_text:
            limitations.append("SKILL.md content was unavailable on disk; scores reflect missing package body.")

        eval_rec = EvaluationRecord(
            evaluation_id=f"eval_{uuid.uuid4().hex[:12]}",
            skill_id=skill_id,
            version_sha256=version.sha256,
            model=model,
            provider=provider,
            fixture_name=resolved_fixture,
            status="completed",
            sample_size=len(cases_to_run),
            metrics=metrics,
            limitations=limitations,
            cases=[*baseline_cases, *skill_cases, *alt_cases],
            created_at=utc_now_iso(),
            completed_at=utc_now_iso(),
        )
        saved = self.repo.record_evaluation(eval_rec)

        self.config.ensure_directories()
        report_file = self.config.evaluations_dir / f"{saved.evaluation_id}.json"
        report_file.write_text(json.dumps(saved.to_dict(), indent=2), encoding="utf-8")

        self.repo.log_operation(
            operation="evaluate_skill",
            actor=actor,
            status="success",
            summary=(
                f"Evaluated {skill_id}@{version.sha256[:12]} on {resolved_fixture} "
                f"(n={saved.sample_size}, success delta={delta['task_success_rate']:+.2%})"
            ),
            skill_id=skill_id,
            details={"evaluation_id": saved.evaluation_id, "delta": delta},
        )
        return saved
