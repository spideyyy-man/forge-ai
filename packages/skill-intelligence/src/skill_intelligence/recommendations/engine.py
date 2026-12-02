"""Deterministic, explainable skill recommendation engine powered by Project Map & task context."""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from skill_intelligence.core.models import RecommendationRecord, SkillRecord
from skill_intelligence.registry.repository import SkillRepository


TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9._-]{1,40}")

STOPWORDS = {
    "the", "and", "for", "with", "this", "that", "from", "into", "your", "our",
    "build", "make", "create", "update", "using", "use", "need", "want", "help",
    "code", "file", "files", "project", "app", "application", "feature", "task",
    "add", "fix", "run", "get", "set", "new", "all", "can", "how", "when",
}

# Cross-domain English words common in both software and unrelated domains.
# They corroborate specific domain matches but cannot trigger a recommendation alone.
GENERIC_DOMAIN_WORDS = {
    "design", "audit", "review", "test", "testing", "protocol", "navigation",
    "writing", "write", "guide", "guidelines", "pattern", "patterns", "best",
    "practices", "practice", "speed", "size", "helper", "tool", "tools", "check",
    "system", "data", "service", "services", "layout", "visual", "model", "models",
    "context", "performance", "optimization", "optimize", "validation", "validate",
    "management", "development", "engineering", "workflow", "reference", "draft",
    "outline", "plan", "config", "configure", "setup", "support", "standard",
    "standards", "quality", "modern", "clean", "general", "native", "client",
    "server", "end", "human", "interface", "technical", "calling", "automation",
    "tuning", "slow", "query", "queries", "booster", "twin", "copy", "duplicate",
}

RELEVANCE_THRESHOLD = 0.24

STACK_TO_CATEGORY: Dict[str, Set[str]] = {
    "react": {"frontend", "design"},
    "next": {"frontend", "devops"},
    "nextjs": {"frontend", "devops"},
    "tailwind": {"frontend", "design"},
    "typescript": {"frontend", "backend"},
    "css": {"frontend", "design"},
    "fastapi": {"backend"},
    "python": {"backend", "agentic"},
    "sqlalchemy": {"backend", "database"},
    "postgres": {"database"},
    "postgresql": {"database"},
    "sqlite": {"database"},
    "supabase": {"database", "backend"},
    "neon": {"database"},
    "playwright": {"testing"},
    "pytest": {"testing", "backend"},
    "vitest": {"testing", "frontend"},
    "jest": {"testing", "frontend"},
    "docker": {"devops"},
    "vercel": {"devops", "frontend"},
    "cloudflare": {"devops"},
    "security": {"security"},
    "auth": {"security", "backend"},
    "oauth": {"security"},
    "llm": {"agentic", "security"},
    "agent": {"agentic"},
    "mcp": {"agentic"},
    "langgraph": {"agentic"},
    "figma": {"design", "frontend"},
}


@dataclass
class ProjectContextInput:
    project_id: Optional[str] = None
    languages: List[str] = field(default_factory=list)
    frameworks: List[str] = field(default_factory=list)
    dependencies: List[str] = field(default_factory=list)
    folders: List[str] = field(default_factory=list)
    task_text: str = ""
    target_agent: Optional[str] = None
    installed_skill_ids: Optional[List[str]] = None


def _tokenize(parts: Sequence[str]) -> Set[str]:
    tokens: Set[str] = set()
    for part in parts:
        for tok in TOKEN_RE.findall((part or "").lower()):
            if len(tok) >= 2 and tok not in STOPWORDS:
                tokens.add(tok)
                for sub in re.split(r"[._-]+", tok):
                    if len(sub) >= 2 and sub not in STOPWORDS:
                        tokens.add(sub)
    return tokens


def _skill_duplicate_signature(skill: SkillRecord) -> Tuple[str, Set[str], Set[str]]:
    """Return (category, title_tokens, domain_description_tokens) for duplicate detection."""
    title_toks = _tokenize([skill.skill_id, skill.name]) - GENERIC_DOMAIN_WORDS
    desc_toks = (
        _tokenize([skill.skill_id, skill.name, skill.description, *skill.required_tools])
        - GENERIC_DOMAIN_WORDS
    )
    return (skill.category or "general").lower(), title_toks, desc_toks


class RecommendationEngine:
    """Explainable, deterministic skill recommender that never auto-installs packages."""

    def __init__(self, repo: SkillRepository):
        self.repo = repo

    def recommend(
        self,
        context: ProjectContextInput,
        *,
        limit: int = 12,
        include_non_recommended: bool = True,
        persist: bool = True,
    ) -> Dict[str, Any]:
        skills = self.repo.list_skills(limit=500)
        if not skills:
            return {
                "project_id": context.project_id,
                "task_text": context.task_text,
                "target_agent": context.target_agent,
                "signals": [],
                "recommendations": [],
                "summary": "No skills registered yet; run discovery or import skills first.",
            }

        stack_tokens = _tokenize(
            [*context.languages, *context.frameworks, *context.dependencies, *context.folders]
        )
        task_tokens = _tokenize([context.task_text])
        all_signals = sorted(stack_tokens | task_tokens)

        if not all_signals:
            insufficient = [
                RecommendationRecord(
                    recommendation_id=f"rec_{uuid.uuid4().hex[:12]}",
                    project_id=context.project_id,
                    task_text=context.task_text or None,
                    skill_id=s.skill_id,
                    outcome="insufficient_evidence",
                    score=0.0,
                    reasons=[
                        "No Project Map stack signals or task description provided; cannot rank relevance honestly."
                    ],
                )
                for s in skills[: min(limit, 5)]
            ]
            if persist:
                self.repo.record_recommendations(insufficient)
            return {
                "project_id": context.project_id,
                "task_text": context.task_text,
                "target_agent": context.target_agent,
                "signals": [],
                "recommendations": [r.to_dict() for r in insufficient],
                "summary": "Insufficient context evidence (provide project stack metadata or task description).",
            }

        inferred_categories: Set[str] = set()
        for sig in all_signals:
            if sig in STACK_TO_CATEGORY:
                inferred_categories.update(STACK_TO_CATEGORY[sig])

        # Build installation coverage map
        installs = self.repo.list_installations()
        installed_by_skill: Dict[str, Set[str]] = {}
        for inst in installs:
            installed_by_skill.setdefault(inst.skill_id, set()).add(inst.agent_id)
        explicit_installed = set(context.installed_skill_ids or [])

        # Build historical evaluation uplift map
        eval_boost: Dict[str, Tuple[float, int]] = {}
        for ev in self.repo.list_evaluations(limit=200):
            delta = ev.metrics.get("delta", {})
            if isinstance(delta, dict):
                succ_delta = float(delta.get("task_success_rate", 0.0) or 0.0)
                prev_delta, prev_n = eval_boost.get(ev.skill_id, (0.0, 0))
                eval_boost[ev.skill_id] = (
                    (prev_delta * prev_n + succ_delta) / (prev_n + 1),
                    prev_n + 1,
                )

        # First pass: compute explainable relevance score per skill
        scored: List[Tuple[float, SkillRecord, List[str], Set[str]]] = []
        for s in skills:
            skill_tokens = _tokenize([s.skill_id, s.name, s.description, s.category, *s.required_tools])
            stack_hits = sorted(stack_tokens & skill_tokens)
            raw_task_hits = sorted(task_tokens & skill_tokens)
            specific_task_hits = [t for t in raw_task_hits if t not in GENERIC_DOMAIN_WORDS]
            generic_task_hits = [t for t in raw_task_hits if t in GENERIC_DOMAIN_WORDS]

            reasons: List[str] = []
            score = 0.0

            if specific_task_hits:
                pts = min(0.50, 0.26 + 0.08 * (len(specific_task_hits) - 1))
                score += pts
                reasons.append(
                    f"Matches specific task keywords: {', '.join(specific_task_hits[:6])} (+{pts:.2f})."
                )
                if generic_task_hits:
                    g_pts = min(0.08, 0.04 * len(generic_task_hits))
                    score += g_pts
                    reasons.append(
                        f"Corroborated by task context words: {', '.join(generic_task_hits[:4])} (+{g_pts:.2f})."
                    )
            elif generic_task_hits:
                if stack_hits:
                    g_pts = min(0.14, 0.07 * len(generic_task_hits))
                    score += g_pts
                    reasons.append(
                        f"Corroborated by generic task words alongside stack match: {', '.join(generic_task_hits[:4])} (+{g_pts:.2f})."
                    )
                else:
                    # Generic cross-domain words alone never pass RELEVANCE_THRESHOLD.
                    g_pts = min(0.12, 0.06 * len(generic_task_hits))
                    score += g_pts
                    reasons.append(
                        f"Weak generic task word overlap only ({', '.join(generic_task_hits[:4])}, +{g_pts:.2f}); insufficient without domain or stack signals."
                    )

            if stack_hits:
                pts = min(0.35, 0.16 + 0.07 * (len(stack_hits) - 1))
                score += pts
                reasons.append(f"Matches project stack signals: {', '.join(stack_hits[:6])} (+{pts:.2f}).")

            if s.category in inferred_categories and (specific_task_hits or stack_hits):
                score += 0.12
                reasons.append(f"Category '{s.category}' aligns with detected project stack (+0.12).")

            if s.skill_id in eval_boost and (specific_task_hits or stack_hits):
                avg_delta, ev_n = eval_boost[s.skill_id]
                if avg_delta > 0:
                    bonus = min(0.10, avg_delta * 0.15)
                    score += bonus
                    reasons.append(
                        f"Historical evaluation uplift +{avg_delta * 100:.1f}% across {ev_n} run(s) (+{bonus:.2f})."
                    )
                elif avg_delta < 0:
                    score = max(0.0, score - 0.10)
                    reasons.append(
                        f"Historical evaluation showed negative delta {avg_delta * 100:.1f}% (-0.10)."
                    )
            else:
                reasons.append("No historical evaluation benchmark recorded yet.")

            scored.append(
                (round(min(1.0, score), 4), s, reasons, set(stack_hits) | set(raw_task_hits))
            )

        scored.sort(key=lambda item: (-item[0], item[1].skill_id))

        # Build metadata + description signatures of already-installed skills for duplicate detection
        installed_signatures: List[Tuple[str, str, Set[str], Set[str]]] = []
        for _, s, _, _ in scored:
            agents_with_skill = installed_by_skill.get(s.skill_id, set())
            is_inst = (
                s.skill_id in explicit_installed
                or (context.target_agent in agents_with_skill if context.target_agent else len(agents_with_skill) > 0)
            )
            if is_inst:
                cat, t_toks, d_toks = _skill_duplicate_signature(s)
                installed_signatures.append((s.skill_id, cat, t_toks, d_toks))

        results: List[RecommendationRecord] = []
        for score, s, reasons, matched_toks in scored:
            agents_with_skill = installed_by_skill.get(s.skill_id, set())
            is_installed = (
                s.skill_id in explicit_installed
                or (context.target_agent in agents_with_skill if context.target_agent else len(agents_with_skill) > 0)
            )

            outcome: str
            if s.trust_status in {"blocked", "rejected"}:
                outcome = "incompatible"
                reasons.append(f"Excluded because trust_status is '{s.trust_status}'.")
            elif context.target_agent and s.compatibility and context.target_agent not in s.compatibility:
                outcome = "incompatible"
                reasons.append(
                    f"Skill compatibility {s.compatibility} does not declare target agent '{context.target_agent}'."
                )
            elif score < RELEVANCE_THRESHOLD:
                outcome = "not_relevant"
                if not matched_toks:
                    reasons.append("No overlap with current project stack or task description.")
                else:
                    reasons.append(
                        f"Score {score:.2f} is below relevance threshold ({RELEVANCE_THRESHOLD:.2f})."
                    )
            elif is_installed:
                outcome = "already_installed"
                where = sorted(agents_with_skill) if agents_with_skill else ["project"]
                reasons.append(f"Already installed in: {', '.join(where)}.")
            else:
                # Check if functionally duplicated by an already-installed skill (title OR description+category overlap)
                dup_of: Optional[str] = None
                dup_detail = ""
                my_cat, my_title, my_desc = _skill_duplicate_signature(s)
                for other_id, other_cat, other_title, other_desc in installed_signatures:
                    if other_id == s.skill_id:
                        continue
                    title_overlap = my_title & other_title
                    title_ratio = len(title_overlap) / max(1, min(len(my_title), len(other_title)))
                    desc_overlap = my_desc & other_desc
                    desc_ratio = len(desc_overlap) / max(1, min(len(my_desc), len(other_desc)))
                    jaccard = len(desc_overlap) / max(1, len(my_desc | other_desc))

                    if len(title_overlap) >= 2 and title_ratio >= 0.65:
                        dup_of = other_id
                        dup_detail = f"shared title terms: {', '.join(sorted(title_overlap)[:5])} ({title_ratio * 100:.0f}%)"
                        break
                    if (
                        my_cat == other_cat
                        and len(desc_overlap) >= 4
                        and (desc_ratio >= 0.60 or jaccard >= 0.45)
                    ):
                        dup_of = other_id
                        dup_detail = f"category '{my_cat}', shared concepts: {', '.join(sorted(desc_overlap)[:6])} ({desc_ratio * 100:.0f}% overlap)"
                        break

                if dup_of:
                    outcome = "duplicate"
                    reasons.append(
                        f"Overlaps substantially with already-installed skill '{dup_of}' ({dup_detail})."
                    )
                elif s.trust_status in {"unreviewed", "stale_review"}:
                    outcome = "review_required"
                    reasons.append(
                        f"Relevant match, but trust_status is '{s.trust_status}'; inspect security report before installing."
                    )
                else:
                    outcome = "recommend"
                    reasons.append("Verified trust status, compatible agent target, and strong context fit.")

            if not include_non_recommended and outcome not in {"recommend", "review_required"}:
                continue

            results.append(
                RecommendationRecord(
                    recommendation_id=f"rec_{uuid.uuid4().hex[:12]}",
                    project_id=context.project_id,
                    task_text=context.task_text or None,
                    skill_id=s.skill_id,
                    outcome=outcome,
                    score=score,
                    reasons=reasons,
                )
            )
            if len(results) >= limit:
                break

        if persist and results:
            self.repo.record_recommendations(results)

        return {
            "project_id": context.project_id,
            "task_text": context.task_text,
            "target_agent": context.target_agent,
            "signals": all_signals[:30],
            "recommendations": [r.to_dict() for r in results],
            "summary": (
                f"Evaluated {len(skills)} skill(s) against {len(all_signals)} context signal(s); "
                f"returned {len(results)} ranked decision(s). No skills were auto-installed."
            ),
        }
