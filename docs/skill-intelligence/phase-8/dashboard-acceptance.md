# Phase 8G — Dashboard Interactive Browser Acceptance Testing (`/skills`)

**Validation Date:** 2026-12-02  
**Browser Engine:** Real Headless Google Chrome (`C:\Program Files\Google\Chrome\Application\chrome.exe`, `--headless=new`) controlled via live Chrome DevTools Protocol (CDP) over WebSocket (`port 9333`).  
**Application Under Test:** Running Next.js 16.4.6 (`http://localhost:3000/skills`) backed by running FastAPI Uvicorn (`http://localhost:8000`) pointed at a 100% isolated temporary `FORGE_SKILL_INTEL_HOME` with disposable mock agent roots and 2 seeded skills (including 1 intentional divergent unmanaged copy in mock Antigravity).

---

## 1. Interactive Click-Through Verification Matrix (26 / 26 PASS)

| # | Acceptance Area | Verified Browser Action & Assertion | Result |
|---:|---|---|---|
| 1 | Authentication Login Gate | Real sign-in through Forge login form (`dev@forge.local`) -> hydrated `/skills` dashboard | **PASS** |
| 2 | Overview Rendering | Verified `Canonical Skills`, `Curated Skill Collections`, `Recent Operation Audit Log` populated from `/api/v1/overview` | **PASS** |
| 3 | Desktop Responsive Layout (`1440×900`) | `document.documentElement.scrollWidth <= window.innerWidth + 8` | **PASS** |
| 4 | Discover — Local Search | Typed `react`, unchecked remote `skills.sh`, clicked `Search` -> rendered `local: 1 hit(s)` | **PASS** |
| 5 | Discover — Local Folder Import | Entered temp folder path `fastapi-live-ui`, clicked `Import Source` -> rendered `Imported skill from local` | **PASS** |
| 6 | Discover — Project-Aware Recommender | Entered `"Build FastAPI Pydantic endpoint"`, clicked `Recommend` -> ranked `fastapi-live-ui` with outcome badge & reasons | **PASS** |
| 7 | Global Library — Filtering | Filtered canonical library by `fastapi-live-ui` -> displayed `FastAPI Live UI` | **PASS** |
| 8 | Skill Inspector — Open Drawer | Clicked `Inspect & Distribute` -> opened modal dialog with `Hash-Bound Security Review` | **PASS** |
| 9 | Skill Inspector — `SKILL.md` Preview & Versions | Verified read-only `SKILL.md` body (`Use Pydantic v2`) & version dropdown populated | **PASS** |
| 10 | Skill Inspector — Static Scan | Clicked `Run Static Scan` -> rendered `Static scan complete` banner | **PASS** |
| 11 | Skill Inspector — Hash-Bound Review | Entered note `"Approved in Phase 8G Chromium QA"`, clicked `Approve Reviewed` -> rendered `Recorded hash-bound trust decision 'reviewed'` | **PASS** |
| 12 | Skill Inspector — Dry-Run Plan | Selected `Codex` (+ default `Forge Runtime`), clicked `Preview Plan (Dry-Run)` -> displayed `action: install` plans | **PASS** |
| 13 | Skill Inspector — Confirm & Apply | Clicked `Confirm & Apply Plan` -> rendered `Applied to 2/2 agent(s)` | **PASS** |
| 14 | Agent Distribution — 5 Adapters | Verified all 5 cards rendered: `Claude Code`, `Antigravity`, `Gemini CLI`, `Codex`, `Forge Runtime` | **PASS** |
| 15 | Agent Distribution — Divergence Alert | Verified `Divergent Copies Detected Across Agents` alert rendered for seeded `react-next-guard` divergence | **PASS** |
| 16 | Agent Distribution — Unmanaged Protection | Verified unmanaged copy displays `Protected (unmanaged)` with no destructive action button | **PASS** |
| 17 | Agent Distribution — Verify Integrity | Clicked `Verify Integrity` -> rendered `Verified ` confirmation banner | **PASS** |
| 18 | Agent Distribution — Dry-Run Sync | Clicked `Dry-Run Sync` -> rendered `Dry-run checked` banner | **PASS** |
| 19 | Agent Distribution — Rollback Confirmation | Clicked `Rollback` -> revealed two-step `Confirm Rollback` / `Cancel` inline guard | **PASS** |
| 20 | Agent Distribution — Rollback Execution | Clicked `Confirm Rollback` -> rendered `Removed newly installed managed copy` | **PASS** |
| 21 | Security Center | Switched tab -> rendered static analysis notice and `fastapi-live-ui` security review report | **PASS** |
| 22 | Updates | Switched tab, clicked `Check Updates Now` -> rendered `Checked ` confirmation banner | **PASS** |
| 23 | Evaluations | Switched tab, clicked `Run Benchmark` -> rendered `Delta (With − Base)`, `Methodology & Limitations`, and per-case list | **PASS** |
| 24 | Mobile Responsive Layout (`390×844`) | Emulated mobile viewport -> `document.documentElement.scrollWidth <= window.innerWidth + 12` | **PASS** |
| 25 | Authentication Boundary | Unauthenticated browser `fetch('http://localhost:8000/api/v1/overview')` returned HTTP `401` | **PASS** |
| 26 | Console & Runtime Health | **0 uncaught JS exceptions**, **0 browser console errors** across entire click-through session | **PASS** |

---

## 2. Subtle UX / Operational Findings Discovered During Live Browser Testing

1. **P3 Operational Note — CORS Origin (`localhost` vs `127.0.0.1`):** Opening `http://127.0.0.1:3000/skills` fails API CORS preflight against `http://localhost:8000/api` because `CORS_ORIGINS` defaults strictly to `http://localhost:3000`. Navigating to `http://localhost:3000/skills` works cleanly. Documented for local setup clarity.
2. **P3 UX Timing Polish — Banner Before Refresh Completion:** In `skill-inspector-drawer.tsx` and `skill-intelligence-center.tsx`, `setActionMsg` / `setBanner` is called immediately before `await refresh()` / `await loadAll()`, meaning buttons stay briefly disabled (~150–300 ms) while the completion toast is already visible. Fast automated clickers must wait for `!button.disabled`; reordering `setActionMsg` / `setBanner` after refresh completion is a clean v1.1 polish item.
3. **Not Covered in Browser Click-Through (Covered by API Tests):** Live multipart `.zip` file upload via browser `<input type="file">`, Git remote clone via UI, and backend-unreachable error screen were covered in `test_skill_intelligence_v1.py` / component rendering code rather than live CDP file-picker automation.

## Verdict for Phase 8G
**PASS (26/26 real Chromium interactive checks passed, 0 console errors, 0 uncaught JS exceptions).**
