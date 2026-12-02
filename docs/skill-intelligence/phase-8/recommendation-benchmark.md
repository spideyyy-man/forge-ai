# Phase 8E — Recommendation Quality Benchmark

**Validation Date:** 2026-12-02  
**Benchmark Script:** Isolated 10-scenario matrix against 10 realistic skills modeled after Forge's real installed community/local library (`vercel-react-best-practices`, `react-perf-duplicate`, `python-fastapi-development`, `supabase-postgres-best-practices`, `llm-security` [unreviewed], `playwright-best-practices`, `web-design-guidelines`, `docs-writer-pro`, `ios-hig-design` [`codex`-only], `blocked-malware-skill` [`blocked`]), with `vercel-react-best-practices` pre-installed in `forge`.  
**Integrity Rule:** Raw, un-tuned results are reported honestly without overfitting heuristics to pass the benchmark.

---

## 1. Ten-Scenario Benchmark Results

| Scenario | Context / Task Summary | Expected Top Outcome | Actual Top Skill & Outcome | Score | Recommended / Review-Required IDs | Verdict / Observation |
|---|---|---|---|---:|---|---|
| **S1 Frontend React** | React/Next.js waterfall + bundle size (`vercel-react-best-practices` installed) | `already_installed` (and `react-perf-duplicate` as `duplicate`) | `react-perf-duplicate` → **`recommend`** (`vercel-react-best-practices` → `already_installed`) | 0.85 | `react-perf-duplicate` | **Partial (P2 defect found):** Correctly marked installed skill `already_installed`, but missed `duplicate` classification because duplicate overlap compares only `skill_id/name/category`, not `description`! |
| **S2 Backend FastAPI** | Async FastAPI + Pydantic + SQLAlchemy | `python-fastapi-development` → `recommend` | `python-fastapi-development` → **`recommend`** | 0.97 | `python-fastapi-development` | **PASS** (0 false positives) |
| **S3 Database SQL** | Postgres/SQLite schema migrations & indexes | `supabase-postgres-best-practices` → `recommend` | `supabase-postgres-best-practices` → **`recommend`** | 0.84 | `supabase-postgres-best-practices`, `python-fastapi-development` | **PASS** (secondary Python backend match explained by `python` + `sqlalchemy` stack signals) |
| **S4 Security Audit** | Prompt injection, OWASP, secret redaction (`llm-security` unreviewed) | `llm-security` → `review_required` | `llm-security` → **`review_required`** | 0.78 | `llm-security`, `python-fastapi-development`, `web-design-guidelines` | **PASS** (correctly enforces `review_required` for unreviewed top skill; secondary matches due to `python`/`audit` tokens) |
| **S5 Testing & Browser** | Playwright E2E browser automation locators | `playwright-best-practices` → `recommend` | `playwright-best-practices` → **`recommend`** | 0.78 | `playwright-best-practices` | **PASS** (0 false positives) |
| **S6 UI/UX Design** | Accessibility contrast, keyboard nav, semantic HTML | `web-design-guidelines` → `recommend` | `web-design-guidelines` → **`recommend`** | 0.62 | `web-design-guidelines` | **PASS** (0 false positives) |
| **S7 Documentation** | API reference README markdown changelog | `docs-writer-pro` → `recommend` | `docs-writer-pro` → **`recommend`** | 0.66 | `docs-writer-pro`, `python-fastapi-development` | **PASS** (secondary hit on token `api`) |
| **S8 Unrelated Task** | FPGA Verilog UART baud rate clock divider ("Design an FPGA…") | All `not_relevant` (0 recommendations) | `ios-hig-design` → `incompatible` (`web-design-guidelines` → **`recommend`**) | 0.22 | `web-design-guidelines` | **FAIL / False Positive (P2):** Single generic English verb `"design"` in task text scored `+0.22 >= 0.15` with zero stack overlap, producing a false positive recommendation! |
| **S9 Incompatible Agent** | Native Apple iOS SwiftUI Xcode (`target_agent="forge"`, skill declares `[codex]`) | `ios-hig-design` → `incompatible` | `ios-hig-design` → **`incompatible`** | 0.66 | `web-design-guidelines` | **PASS on incompatibility** (also notes secondary `layout` token hit on `web-design-guidelines`) |
| **S10 Missing Metadata** | Empty stack + empty task text | `insufficient_evidence` | All returned skills → **`insufficient_evidence`** | 0.00 | *(none)* | **PASS** (honestly refuses to rank without context) |

---

## 2. Coverage of All Seven Outcome States & Stability

- **Outcomes exercised in 10-scenario matrix:** `recommend`, `already_installed`, `not_relevant`, `incompatible`, `review_required`, `insufficient_evidence` (6/7).
- **`duplicate` outcome verification:** Verified separately in `test_8e_recommendation_matrix_all_seven_outcomes_and_stability` (`react-perf-kit` vs `react-perf-dup` where title/name tokens share >= 70% overlap -> `outcome="duplicate"`). In the realistic S1 case where duplicate skills have different titles (`Vercel React Best Practices` vs `React Performance Optimization Guide`) but overlapping descriptions, name-only tokenization missed the duplicate.
- **Explanations (`reasons`):** **100%** of recommendations across all 10 scenarios included explicit, human-readable score attributions and trust/compatibility rationales (`all_have_reasons: true`).
- **Deterministic stability:** **100%** identical ordered `(skill_id, score, outcome)` tuples across repeated runs (`deterministic_stability: true`).
- **Zero auto-install:** Verified `list_installations()` never mutated during recommendation runs.

---

## 3. Honest Quality Findings (P2)

1. **P2 — Single-Token Generic Verb False Positives (S8):** Requiring either `>= 2` matched tokens or a stack/framework hit (or raising the `not_relevant` floor from `0.15` to `>= 0.30` and adding generic verbs like `"design"`, `"audit"`, `"build"` to task-only dampening) would eliminate the S8 FPGA false positive.
2. **P2 — Description-Level Duplicate Detection (S1):** Duplicate detection currently tokenizes only `[skill_id, name, category]`, missing functionally duplicate skills with distinct branding/naming (`vercel-react-best-practices` vs `react-perf-duplicate`). Expanding overlap comparison to include normalized description keywords would improve duplicate recall.

## Verdict for Phase 8E
**CONDITIONALLY PASSED:** Explainable, deterministic, safe (never auto-installs, enforces `review_required` & `incompatible` & `insufficient_evidence`), and achieves **8/10** exact top-skill/outcome matches, with **2 clearly documented P2 heuristic precision/duplicate weaknesses** (`S1` missed description-level duplicate, `S8` single-word `"design"` false positive).
