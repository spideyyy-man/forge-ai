# Phase 9 / v1.1 — Recommendation Engine Precision & Duplicate Detection (B1)

**Date:** 2026-12-02  
**Target Module:** `packages/skill-intelligence/src/skill_intelligence/recommendations/engine.py`  
**Regression Tests:** `packages/skill-intelligence/tests/test_phase9_v11.py` (`test_b1_generic_single_word_does_not_trigger_false_positive`, `test_b1_description_aware_duplicate_detection_and_determinism`)

---

## 1. Root Cause Diagnosed (BEFORE)

Phase 8E verified that all 7 honest recommendation outcomes (`recommend`, `already_installed`, `duplicate`, `incompatible`, `review_required`, `not_relevant`, `insufficient_evidence`) worked deterministically, but flagged a P2 precision gap:

1. **Generic single-word false positives:** Any single overlapping token between a task prompt and a skill's metadata scored `+0.22`, which immediately cleared the relevance threshold (`0.15`) even when the only match was an ambiguous cross-domain noun/verb such as `design`, `audit`, `protocol`, `navigation`, `writing`, `testing`, or `review`.
   - Example: `"Design Verilog RTL clock divider for Xilinx FPGA synthesis"` matched web UI design skills solely on `"design"`.
   - Example: `"Audit quarterly corporate tax ledger and GAAP balance sheet"` matched web accessibility/security audit skills solely on `"audit"`.
   - Example: `"Compute maritime celestial GPS navigation waypoint bearings"` matched UX navigation skills solely on `"navigation"`.
2. **Title-only duplicate detection:** Duplicate suppression (`duplicate` outcome) previously compared only normalized `skill_id` / `name` tokens, missing functionally overlapping skills whose names differed (e.g., `python-fastapi-development` vs `api-service-twin`, or `postgres-query-tuning` vs `pg-index-advisor`).

---

## 2. Implemented Changes (Generalizable, No Hardcoded Examples)

In `packages/skill-intelligence/src/skill_intelligence/recommendations/engine.py`:

1. **Generic vs specific token weighting:**
   - Added a compact `GENERIC_DOMAIN_WORDS` set for common cross-domain verbs/nouns (`design`, `audit`, `review`, `test`, `testing`, `writing`, `navigation`, `protocol`, `architecture`, `system`, `workflow`, `guide`, `analysis`, `plan`, `check`, `report`, `process`, `management`, `optimization`, `best`, `practices`, `guidelines`, `patterns`).
   - Raised `RELEVANCE_THRESHOLD` from `0.15` to `0.24`.
   - Specific technical tokens (stack names, frameworks, domain terminology) score `+0.26` for the first match and up to `+0.38` for multiple matches.
   - Generic tokens alone are capped at `<= 0.12` (below `0.24`) unless corroborated by at least one specific stack/language/framework/domain keyword or category signal.
2. **Metadata + description-aware duplicate detection (`_skill_duplicate_signature`):**
   - Compares candidate skills against already-installed skills using BOTH normalized title tokens AND same-category description concept signatures (non-generic descriptive tokens).
   - Flags `duplicate` when title tokens strongly overlap OR when same-category descriptions share `>= 4` specific concept tokens with overlap ratio `>= 0.60` (or Jaccard `>= 0.45`).
   - Includes the exact matched installed skill ID and shared concept tokens in `reasons[]` for full explainability.
3. **Preserved guarantees:**
   - All 7 honest outcomes remain intact (`recommend`, `already_installed`, `duplicate`, `incompatible`, `review_required`, `not_relevant`, `insufficient_evidence`).
   - Ranking remains 100% deterministic (`score` descending, `skill_id` ascending) and zero-cost offline.

---

## 3. Before / After Benchmark Results (18-Scenario Suite)

Evaluated against an identical 18-scenario benchmark (10 positive/installed/review/incompatible targets, 1 empty-context scenario, 2 description-level duplicate pairs, and 7 unrelated cross-domain tasks):

| Metric | BEFORE (v1.0.0-rc.1) | AFTER (v1.1 / B1) | Change |
| --- | ---: | ---: | --- |
| Positive target recall | `10/10` (100%) | **`10/10` (100%)** | Preserved |
| Description-level duplicate recall | `0/2` (0%) | **`2/2` (100%)** | **+100 pts** |
| Unrelated-task false positive scenarios | `5/7` (71.4%) | **`0/7` (0.0%)** | **−71.4 pts (eliminated)** |
| All 7 honest outcomes observed | `No (6/7)` | **`Yes (7/7)`** | Full coverage |
| Deterministic repeatability | Pass | **Pass** | Preserved |

### Unrelated-Domain Scenarios (Before vs After)

| Scenario | Task Summary | BEFORE | AFTER |
| --- | --- | --- | --- |
| `U01_fpga_design` | Verilog RTL clock divider for FPGA | FP (`0.22`) | **0 FPs** |
| `U02_cad_review` | Mechanical CAD tolerance review | 0 FPs | **0 FPs** |
| `U03_rtos_timing` | Embedded RTOS interrupt latency | 0 FPs | **0 FPs** |
| `U04_finance_audit` | Corporate tax ledger & GAAP audit | FP (`0.22`) | **0 FPs** |
| `U05_chemistry_test` | Titration lab chemistry protocol | FP (`0.22`) | **0 FPs** |
| `U06_gps_nav` | Maritime GPS navigation bearings | FP (`0.22`) | **0 FPs** |
| `U07_novel_writing` | Fantasy novel chapters & arcs | FP (`0.22`) | **0 FPs** |

### Positive & Duplicate Scenarios (After)

- `B01_postgres` → `supabase-postgres-best-practices:recommend (0.70)`
- `B02_playwright` → `playwright-best-practices:recommend (0.82)`
- `B03_ui_a11y` → `web-design-guidelines:recommend (0.70)`
- `B04_docs` → `docs-writer-pro:recommend (0.70)`
- `B05_devops` → `docker-ci-deploy:recommend (0.78)`
- `B06_agentic` → `mcp-agent-patterns:recommend (0.93)`
- `B07_react_task_only` → `vercel-react-best-practices:already_installed (0.66)` + `react-perf-duplicate:duplicate`
- `B08_fastapi_dup` → `python-fastapi-development:already_installed (1.00)` + `api-service-twin:duplicate`
- `B09_security_unrev` → `llm-security:review_required (0.78)`
- `B10_incompat_agent` → `ios-hig-design:incompatible (0.74)`
- `B11_empty_context` → `insufficient_evidence`

---

## 4. Remaining Limitations

- Lexical + metadata-concept matching is deterministic and zero-cost, but cannot infer purely synonymous concepts that share neither domain keywords nor category overlap without optional semantic embeddings.
- Skills with sparse or empty `description` fields in `SKILL.md` frontmatter rely primarily on title and body keyword signals.
