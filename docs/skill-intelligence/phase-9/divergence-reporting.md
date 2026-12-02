# Phase 9 / v1.1 — Unified Divergence Reporting Model (B3)

**Date:** 2026-12-02  
**Target Modules:**
- `packages/skill-intelligence/src/skill_intelligence/storage/database.py` (Migration v2: `source_copies`)
- `packages/skill-intelligence/src/skill_intelligence/registry/repository.py` (`detect_duplicates_and_divergence()`, `get_overview_metrics()`)
- `packages/skill-intelligence/src/skill_intelligence/discovery/sources.py`
- `packages/skill-intelligence/src/skill_intelligence/cli/main.py` (`forge-skills divergence`)
- `apps/api/app/api/skill_intelligence.py` (`GET /v1/divergence`, enriched `GET /v1/installations` & `GET /v1/overview`)
- `apps/web/src/components/skills/skill-intelligence-center.tsx` (Overview & Agent Distribution unified divergence breakdown)

**Regression Tests:**
- `packages/skill-intelligence/tests/test_phase9_v11.py` (`test_b3_unified_divergence_distinguishes_agent_vs_cross_root_and_versions`, `test_b3_sqlite_migration_v1_to_v2_idempotent`)
- `apps/api/tests/test_skill_intelligence_v1.py` (`test_v1_unified_divergence_and_legacy_cache_invalidation`)

---

## 1. Ambiguity Resolved

In Phase 8A, two true but distinct numbers appeared side by side without a single unifying schema:
- **23 divergent skills** across detected **agent installation roots** (e.g., `~/.claude/skills` vs `~/.gemini/config/skills`).
- **74 divergent skills** across **all 8 audited roots** (including canonical shared mirrors such as `~/.agents/skills` and repository roots).

Both numbers were accurate, but users and operators needed one unified vocabulary explaining why they differ and preventing accidental conflation of logical skills, immutable versions, agent installations, and extra source-root copies.

---

## 2. Unified Data Model

SQLite Migration v2 adds the `source_copies` table (automatically upgraded idempotently from v1 databases) recording every physical copy observed across both agent roots and extra local/repository roots.

`detect_duplicates_and_divergence()` (exposed via `GET /v1/divergence`, `GET /v1/installations`, `GET /v1/overview`, and `forge-skills divergence`) now returns one consistent, backward-compatible model:

| Concept | Field Name | Real 8-Root Workstation Count | Definition |
| --- | --- | ---: | --- |
| **Logical Skill Identity** | `logical_skills_count` | **444** | Distinct canonical `skill_id` entries in the registry |
| **Immutable Content Versions** | `immutable_versions_count` | **518** | Distinct `(skill_id, sha256)` content snapshots |
| **Multi-Version Logical Skills** | `multi_version_skills_count` | **74** | Logical skills with `>= 2` distinct immutable SHA-256 versions |
| **Source-Root Copies** | `source_root_copies_count` | **1,048** | Total active physical skill directories observed across all agent + shared + repository roots |
| **Agent-Specific Installations** | `agent_installations_count` | **550** | Active installations inside the 5 agent adapter roots |
| **Unmanaged Installations** | `unmanaged_installations_count` | **550** | Agent installations not created/adopted by Forge (protected from silent overwrite) |
| **Agent-Installed Duplicated** | `agent_duplicated_count` (`duplicated_count`) | **106** | Logical skills installed in `>= 2` agent roots |
| **Agent-Installed Divergent** | `agent_divergent_count` (`divergent_count`) | **23** | Logical skills installed in `>= 2` agent roots with differing SHA-256 hashes |
| **Cross-Root Duplicated** | `cross_root_duplicated_count` | **444** | Logical skills present in `>= 2` roots across all scanned agent + extra roots |
| **Cross-Root Divergent** | `cross_root_divergent_count` | **74** | Logical skills present across multiple roots with `>= 2` differing SHA-256 hashes |

Legacy fields (`duplicated_count`, `divergent_count`, `duplicated`, `divergent`) remain preserved as exact aliases for agent-level metrics so existing API/CLI consumers stay 100% backward-compatible.

---

## 3. CLI, API & Dashboard Integration

- **CLI:** `forge-skills --json divergence` outputs the complete unified divergence report (verified via CLI smoke test).
- **API:**
  - `GET /v1/divergence` returns the full unified report.
  - `GET /v1/installations` includes both agent-level and cross-root counts + top 50 `cross_root_divergent` entries.
  - `GET /v1/overview` includes `agent_divergent_skills`, `cross_root_duplicated_skills`, `cross_root_divergent_skills`, `multi_version_skills`, and `source_root_copies`.
- **Forge Web (`/skills`):**
  - **Overview** Ecosystem Signals card displays both `agent divergent` and `cross-root divergent` counts explicitly.
  - **Agent Distribution** tab displays a 5-card Unified Divergence Summary (`Logical Skills`, `Source-Root Copies`, `Agent Installations`, `Agent-Installed Divergent`, `Cross-Root Divergent`) and separates Agent-Installed Divergence from Cross-Root Multi-Version Divergence inside the alert card, with click-to-inspect navigation.
