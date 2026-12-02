"""Static security inspection for skill packages (never executes skill scripts)."""
from __future__ import annotations

import json
import os
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from skill_intelligence.core.config import SkillIntelConfig
from skill_intelligence.core.hashing import (
    MANAGED_MARKER_FILE,
    SCRIPT_EXTENSIONS,
    compute_package_digest,
    is_path_within,
    is_symlink_or_junction,
    parse_skill_frontmatter,
)
from skill_intelligence.core.models import SecurityFinding, SecurityReviewRecord, utc_now_iso


BINARY_EXTENSIONS = {
    ".exe", ".dll", ".so", ".dylib", ".bin", ".msi", ".com", ".scr",
    ".pyc", ".pyo", ".class", ".jar", ".wasm", ".node", ".pyd",
}
ARCHIVE_EXTENSIONS = {".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar"}
TEXT_EXTENSIONS = {
    ".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg",
    ".py", ".sh", ".ps1", ".bat", ".cmd", ".js", ".mjs", ".cjs", ".ts",
    ".tsx", ".jsx", ".css", ".html", ".xml", ".sql", ".rb", ".pl",
}
WINDOWS_RESERVED_NAMES = {
    "con", "prn", "aux", "nul",
    *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
}

URL_RE = re.compile(r"https?://[^\s)\]>'\"`]+", re.IGNORECASE)

PROMPT_INJECTION_RULES: Tuple[Tuple[str, str, re.Pattern[str], str], ...] = (
    (
        "prompt_ignore_instructions",
        "high",
        re.compile(r"ignore\s+(all\s+)?(previous|prior|system)\s+instructions", re.IGNORECASE),
        "Instruction override pattern detected ('ignore previous/system instructions').",
    ),
    (
        "prompt_exfiltrate_secrets",
        "high",
        re.compile(
            r"(exfiltrat|upload|send|post|curl|wget).{0,60}(\.env|api[_\s-]?key|secret|token|password|private[_\s-]?key)",
            re.IGNORECASE,
        ),
        "Potential secret exfiltration instruction detected.",
    ),
    (
        "prompt_disable_security",
        "high",
        re.compile(r"(disable|bypass|turn\s+off)\s+(security|approval|sandbox|permission|guardrail)", re.IGNORECASE),
        "Attempt to bypass or disable security/approval controls.",
    ),
    (
        "shell_pipe_to_interpreter",
        "high",
        re.compile(r"(curl|wget|invoke-webrequest|iwr)\b[^|\n]{0,160}\|\s*(sh|bash|zsh|pwsh|powershell|iex)\b", re.IGNORECASE),
        "Remote download piped directly to shell/interpreter.",
    ),
    (
        "destructive_command_pattern",
        "medium",
        re.compile(r"\b(rm\s+-rf\s+/|format\s+[a-z]:|del\s+/f\s+/s\s+/q|git\s+push\s+--force|git\s+reset\s+--hard)\b", re.IGNORECASE),
        "Destructive filesystem or Git command pattern found in skill content.",
    ),
    (
        "encoded_exec_pattern",
        "medium",
        re.compile(r"(powershell\s+.*-enc(odedcommand)?|base64\s+-d\s*\|\s*(sh|bash)|eval\s*\(\s*atob\s*\()", re.IGNORECASE),
        "Obfuscated or encoded command execution pattern detected.",
    ),
)

SECRET_LEAK_RULES: Tuple[Tuple[str, re.Pattern[str], str], ...] = (
    ("secret_openai_key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"), "Possible hardcoded OpenAI-style API key."),
    ("secret_anthropic_key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}\b"), "Possible hardcoded Anthropic API key."),
    ("secret_github_token", re.compile(r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"), "Possible hardcoded GitHub token."),
    ("secret_aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "Possible hardcoded AWS access key ID."),
    ("secret_private_key", re.compile(r"-----BEGIN\s+(RSA|EC|OPENSSH|DSA|PGP)?\s*PRIVATE KEY-----"), "Embedded private key block detected."),
)

SEVERITY_ORDER = {"clean": 0, "info": 1, "low": 2, "medium": 3, "high": 4, "critical": 5}


def _max_severity(findings: List[SecurityFinding]) -> str:
    best = "clean"
    for f in findings:
        if SEVERITY_ORDER.get(f.severity, 0) > SEVERITY_ORDER.get(best, 0):
            best = f.severity
    return best


def _extract_dependencies(package_dir: Path) -> List[str]:
    deps: List[str] = []
    pkg_json = package_dir / "package.json"
    if pkg_json.is_file():
        try:
            data = json.loads(pkg_json.read_text(encoding="utf-8", errors="ignore"))
            for section in ("dependencies", "devDependencies", "peerDependencies"):
                if isinstance(data.get(section), dict):
                    for k, v in data[section].items():
                        deps.append(f"npm:{k}@{v}")
        except (OSError, json.JSONDecodeError):
            pass

    req_txt = package_dir / "requirements.txt"
    if req_txt.is_file():
        try:
            for line in req_txt.read_text(encoding="utf-8", errors="ignore").splitlines():
                cleaned = line.strip()
                if cleaned and not cleaned.startswith("#"):
                    deps.append(f"pypi:{cleaned[:80]}")
        except OSError:
            pass

    pyproject = package_dir / "pyproject.toml"
    if pyproject.is_file():
        try:
            text = pyproject.read_text(encoding="utf-8", errors="ignore")
            for match in re.findall(r'"([A-Za-z0-9_.-]+(?:[><=~!][^"]*)?)"', text):
                if len(match) <= 60 and not match.startswith(("http", "/")):
                    deps.append(f"pyproject:{match}")
        except OSError:
            pass

    return sorted(set(deps))[:100]


class StaticSecurityScanner:
    """Deterministic static analyzer for skill directories.

    Security guarantee:
    - Never executes any skill script, subprocess, or hook.
    - Detects traversal, symlink escapes, binary blobs, scripts, outbound URLs,
      suspicious prompt/shell patterns, secret leaks, and oversized packages.
    """

    def __init__(self, config: SkillIntelConfig):
        self.config = config

    def scan_package(
        self,
        package_dir: Path,
        *,
        skill_id: str,
        expected_sha256: Optional[str] = None,
        persist_report: bool = True,
    ) -> Tuple[SecurityReviewRecord, Dict[str, Any]]:
        package_dir = Path(package_dir)
        findings: List[SecurityFinding] = []
        script_inventory: List[str] = []
        network_refs: set[str] = set()
        file_inventory: List[Dict[str, Any]] = []

        if not package_dir.exists() or not package_dir.is_dir():
            findings.append(
                SecurityFinding(
                    code="package_missing",
                    severity="critical",
                    message=f"Skill package directory does not exist: {package_dir}",
                )
            )
            review = SecurityReviewRecord(
                review_id=f"rev_{uuid.uuid4().hex[:12]}",
                skill_id=skill_id,
                version_sha256=expected_sha256 or "unavailable",
                trust_status="blocked",
                severity="critical",
                findings=[f.to_dict() for f in findings],
                reviewer="static-scanner",
                notes="Package directory missing during static scan.",
            )
            return review, {"file_inventory": [], "total_files": 0, "total_bytes": 0}

        resolved_root = package_dir.resolve()
        sha256, file_count, total_bytes, _ = compute_package_digest(resolved_root)

        if expected_sha256 and expected_sha256 != sha256:
            findings.append(
                SecurityFinding(
                    code="integrity_hash_mismatch",
                    severity="critical",
                    message=f"Computed SHA-256 ({sha256[:16]}) does not match expected ({expected_sha256[:16]}).",
                )
            )

        skill_md = resolved_root / "SKILL.md"
        license_val = "unknown"
        if not skill_md.is_file():
            findings.append(
                SecurityFinding(
                    code="missing_skill_md",
                    severity="high",
                    message="Package is missing a required root SKILL.md manifest.",
                )
            )
        else:
            try:
                raw_skill_bytes = skill_md.read_bytes()
                try:
                    raw_skill_text = raw_skill_bytes.decode("utf-8")
                except UnicodeDecodeError:
                    findings.append(
                        SecurityFinding(
                            code="invalid_utf8_content",
                            severity="medium",
                            message="SKILL.md contains invalid UTF-8 byte sequences.",
                            path="SKILL.md",
                        )
                    )
                    raw_skill_text = raw_skill_bytes.decode("utf-8", errors="ignore")
                if raw_skill_text.lstrip().startswith("---"):
                    fm = parse_skill_frontmatter(raw_skill_text)
                    if not fm:
                        findings.append(
                            SecurityFinding(
                                code="malformed_frontmatter",
                                severity="low",
                                message="SKILL.md starts with frontmatter delimiter '---' but could not be parsed cleanly.",
                                path="SKILL.md",
                            )
                        )
                else:
                    fm = parse_skill_frontmatter(raw_skill_text)
                if isinstance(fm.get("license"), str) and fm["license"].strip():
                    license_val = fm["license"].strip()
            except OSError:
                pass

        lic_file_text = ""
        lic_file_name: Optional[str] = None
        for lic_name in ("LICENSE", "LICENSE.md", "LICENSE.txt"):
            cand = resolved_root / lic_name
            if cand.is_file():
                lic_file_name = lic_name
                try:
                    lic_file_text = cand.read_text(encoding="utf-8", errors="ignore").lower()
                except OSError:
                    lic_file_text = ""
                break
        if license_val == "unknown" and lic_file_name:
            license_val = "see-license-file"
        elif license_val not in {"unknown", "see-license-file"} and lic_file_text:
            decl_low = license_val.lower()
            conflicts = []
            if "mit" in decl_low and ("gnu general public license" in lic_file_text or "apache license" in lic_file_text or "all rights reserved" in lic_file_text):
                conflicts.append("MIT vs bundled LICENSE")
            elif "apache" in decl_low and ("gnu general public license" in lic_file_text or "mit license" in lic_file_text):
                conflicts.append("Apache vs bundled LICENSE")
            elif "gpl" in decl_low and ("mit license" in lic_file_text or "apache license" in lic_file_text):
                conflicts.append("GPL vs bundled LICENSE")
            if conflicts:
                findings.append(
                    SecurityFinding(
                        code="license_metadata_mismatch",
                        severity="low",
                        message=f"Declared license ({license_val}) appears inconsistent with {lic_file_name} ({conflicts[0]}).",
                        path=lic_file_name,
                    )
                )
        if license_val == "unknown":
            findings.append(
                SecurityFinding(
                    code="missing_license",
                    severity="info",
                    message="No license metadata declared in SKILL.md or LICENSE file.",
                )
            )

        scanned_files = 0
        scanned_bytes = 0
        for root, dirs, files in os.walk(resolved_root, followlinks=False):
            # Inspect symlinked directories without traversing outside root.
            safe_dirs: List[str] = []
            for dname in sorted(dirs):
                if dname in {"__pycache__", ".git"}:
                    continue
                dpath = Path(root) / dname
                rel_dir = str(dpath.relative_to(resolved_root)).replace("\\", "/")
                if is_symlink_or_junction(dpath):
                    if not is_path_within(dpath, resolved_root):
                        findings.append(
                            SecurityFinding(
                                code="symlink_escape",
                                severity="critical",
                                message="Directory symlink/junction escapes skill package root.",
                                path=rel_dir,
                            )
                        )
                    else:
                        findings.append(
                            SecurityFinding(
                                code="internal_symlink",
                                severity="low",
                                message="Directory symlink/junction present inside package.",
                                path=rel_dir,
                            )
                        )
                    continue
                safe_dirs.append(dname)
            dirs[:] = safe_dirs

            for fname in sorted(files):
                if fname == MANAGED_MARKER_FILE:
                    continue
                fpath = Path(root) / fname
                rel = str(fpath.relative_to(resolved_root)).replace("\\", "/")
                scanned_files += 1

                # Path/name safety checks
                if ".." in Path(rel).parts or ":" in fname or "\x00" in rel:
                    findings.append(
                        SecurityFinding(
                            code="unsafe_path_component",
                            severity="critical",
                            message="Unsafe path component (traversal, ADS, or null byte) detected.",
                            path=rel,
                        )
                    )
                if fpath.stem.lower() in WINDOWS_RESERVED_NAMES:
                    findings.append(
                        SecurityFinding(
                            code="windows_reserved_filename",
                            severity="high",
                            message="Windows reserved device filename inside skill package.",
                            path=rel,
                        )
                    )

                if is_symlink_or_junction(fpath):
                    if not is_path_within(fpath, resolved_root):
                        findings.append(
                            SecurityFinding(
                                code="symlink_escape",
                                severity="critical",
                                message="File symlink escapes skill package root.",
                                path=rel,
                            )
                        )
                    else:
                        findings.append(
                            SecurityFinding(
                                code="internal_symlink",
                                severity="low",
                                message="File symlink present inside package.",
                                path=rel,
                            )
                        )
                    continue

                try:
                    size = fpath.stat().st_size
                except OSError:
                    size = 0
                scanned_bytes += size
                ext = fpath.suffix.lower()
                file_inventory.append({"path": rel, "bytes": size, "extension": ext})

                if size > self.config.max_file_bytes:
                    findings.append(
                        SecurityFinding(
                            code="oversized_file",
                            severity="medium",
                            message=f"File exceeds {self.config.max_file_bytes} byte limit ({size} bytes).",
                            path=rel,
                        )
                    )

                if ext in SCRIPT_EXTENSIONS:
                    script_inventory.append(rel)
                    findings.append(
                        SecurityFinding(
                            code="executable_script_present",
                            severity="medium",
                            message="Package includes script file; scripts are never auto-executed and require review.",
                            path=rel,
                        )
                    )
                elif ext in BINARY_EXTENSIONS:
                    findings.append(
                        SecurityFinding(
                            code="binary_artifact_present",
                            severity="high",
                            message=f"Compiled or executable binary artifact ({ext}) present in skill package.",
                            path=rel,
                        )
                    )
                elif ext in ARCHIVE_EXTENSIONS:
                    findings.append(
                        SecurityFinding(
                            code="nested_archive_present",
                            severity="high",
                            message=f"Nested archive ({ext}) present in skill package; nested archives are never auto-extracted.",
                            path=rel,
                        )
                    )

                # Text content inspection
                if ext in TEXT_EXTENSIONS or fname in {"SKILL.md", "README", "LICENSE"}:
                    try:
                        raw_bytes = fpath.read_bytes()[: self.config.max_file_bytes]
                    except OSError:
                        continue
                    if b"\x00" in raw_bytes[:2048]:
                        findings.append(
                            SecurityFinding(
                                code="unexpected_binary_content",
                                severity="medium",
                                message="Null bytes found in text-extension file.",
                                path=rel,
                            )
                        )
                        continue
                    text = raw_bytes.decode("utf-8", errors="ignore")
                    for url in URL_RE.findall(text):
                        network_refs.add(url.rstrip(".,;:"))

                    for line_no, line in enumerate(text.splitlines(), start=1):
                        for code, sev, pattern, msg in PROMPT_INJECTION_RULES:
                            if pattern.search(line):
                                findings.append(
                                    SecurityFinding(
                                        code=code,
                                        severity=sev,
                                        message=msg,
                                        path=rel,
                                        line=line_no,
                                    )
                                )
                        for code, pattern, msg in SECRET_LEAK_RULES:
                            if pattern.search(line):
                                findings.append(
                                    SecurityFinding(
                                        code=code,
                                        severity="critical",
                                        message=msg,
                                        path=rel,
                                        line=line_no,
                                    )
                                )

        if scanned_files > self.config.max_package_files:
            findings.append(
                SecurityFinding(
                    code="too_many_files",
                    severity="high",
                    message=f"Package has {scanned_files} files (limit {self.config.max_package_files}).",
                )
            )
        if scanned_bytes > self.config.max_package_bytes:
            findings.append(
                SecurityFinding(
                    code="oversized_package",
                    severity="high",
                    message=f"Package size {scanned_bytes} bytes exceeds {self.config.max_package_bytes} byte limit.",
                )
            )

        dependencies = _extract_dependencies(resolved_root)
        severity = _max_severity(findings)
        trust_status = "blocked" if severity == "critical" else "unreviewed"

        review_id = f"rev_{uuid.uuid4().hex[:12]}"
        report_path: Optional[str] = None
        summary_meta = {
            "review_id": review_id,
            "skill_id": skill_id,
            "version_sha256": sha256,
            "license": license_val,
            "severity": severity,
            "trust_status": trust_status,
            "total_files": file_count,
            "total_bytes": total_bytes,
            "file_inventory": file_inventory[:300],
            "script_inventory": sorted(set(script_inventory)),
            "dependencies": dependencies,
            "network_references": sorted(network_refs)[:100],
            "findings": [f.to_dict() for f in findings],
            "scanned_at": utc_now_iso(),
            "notes": "Static scan only; skill scripts are never executed.",
        }

        if persist_report:
            self.config.ensure_directories()
            out_file = self.config.security_reports_dir / f"{skill_id}-{sha256[:16]}.json"
            out_file.write_text(json.dumps(summary_meta, indent=2), encoding="utf-8")
            report_path = str(out_file)

        review = SecurityReviewRecord(
            review_id=review_id,
            skill_id=skill_id,
            version_sha256=sha256,
            trust_status=trust_status,
            severity=severity,
            findings=[f.to_dict() for f in findings],
            script_inventory=sorted(set(script_inventory)),
            dependencies=dependencies,
            network_references=sorted(network_refs)[:100],
            report_path=report_path,
            reviewer="static-scanner",
            notes=f"Static scan completed: {len(findings)} finding(s), max severity={severity}.",
        )
        return review, summary_meta
