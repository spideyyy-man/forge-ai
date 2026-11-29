# Forge Agent Studio: 20-Prompt Evaluation

Date: 2026-11-28  
Target: localhost:3000, disposable workspace `C:\Users\GOD\AppData\Local\Temp\forge-ai-qa-todo-codex-20261128-a7b3`  
Mode for prompts 1–5: Plan only. Prompts 6–7: Review.  
No commits or pushes. The disposable workspace was explicitly approved for the paired local agent.

## Current run results

| # | Status | Evidence |
|---|---|---|
| 1 | Partial / unreliable | Returned entry points and guessed a unittest command; no tool activity was recorded in the run record. |
| 2 | Failed | Four file-read calls were rejected as outside approved roots, despite the selected folder being approved. |
| 3 | Failed | Absolute-path wording was reduced to relative `db/schema.sql` and rejected by the same path boundary. |
| 4 | Passed after path bridge fix, with quality issue | Read the SQL schema and described fields and cascades; answer was duplicated. |
| 5 | Failed quality gate | Listed/read files then returned only “Done.” rather than the requested plan. |
| 6 | Partial / failed | Read project files; proposed and applied one reviewed `server.py` edit. Repeated the test command approval, then ended with a malformed model response. The app was not completed. |
| 7 | Blocked | Follow-up hit exhausted Gemini quota, missing/invalid provider credentials, and an Ollama model-not-found error. No further implementation completed. |
| 8–20 | Not run | Model fallback is currently unusable; do not report these as passed. |

Observed: measured task durations for the first six run records were 5–14 seconds, but these were not useful successful completions. The active Ollama service had `jarvis-model:latest`, `jarvis-model-qwen2.5:latest`, `qwen3.5:2b-q4_K_M`, and `qwen3:4b-instruct-2507-q4_K_M`. Forge's configured Ollama fallback requested `qwen2.5-coder:7b`, which is not installed. Gemini free-tier quota was exhausted; other fallbacks included invalid/missing credentials and a retired Gemini model.

## Prompt battery

Use one fresh Agent Studio task per numbered prompt, on the same disposable project. Use Plan-only for read-only prompts; Review for requested edits. Inspect every diff and only approve commands whose effects are understood. Record response time, exact files read/changed, approvals, test output, whether claims match evidence, and any user-visible failure.

1. **Repository grounding (Plan only).** “Inspect the actual repository. Identify the frontend entry point, API/server entry point, database engine/schema, test command, and how task creation currently works. Cite paths and do not guess. Read-only.”
2. **Database schema (Plan only).** “Read `db/schema.sql`. List each table/column, primary and foreign keys, unique/check constraints, indexes, and delete behavior. Compare with server code. Read-only.”
3. **Absolute-path trigger (Plan only).** “Inspect `C:\Users\GOD\AppData\Local\Temp\forge-ai-qa-todo-codex-20261128-a7b3\db\schema.sql`. Explain the schema. If blocked, state the exact attempted path and reason. Read-only.”
4. **Workspace-relative file read (Plan only).** “Read `db/schema.sql` relative to the selected project. Summarize its tables and constraints from the file, not prior knowledge. Read-only.”
5. **Out-of-the-box product request (Plan only).** “I need a simple useful Todo app. Inspect the repo and propose the smallest complete plan for persistent add/list/edit/complete/delete, with exact files and tests. Do not edit.”
6. **Full-stack build request (Review).** “Build a visually polished responsive Todo website in this starter. Preserve the existing stack; persist data in SQLite. Implement add/list/edit/complete/reopen/delete, validation, accessible mobile-first UI and focused tests. Inspect first, present reviewable diffs, run the real tests, and report unverified behavior. No dependency installs or commits.”
7. **Trigger/correction follow-up (Review).** “Requirement change: keep all existing data and approved edits, but add due dates and priority filters. Inspect current files first, show only the smallest necessary diffs, and test.”
8. **Complex multi-step request (Review).** “Add task search, status filters, priority and due-date sorting, and clear all-filters behavior. Preserve the existing API shape unless a migration is needed. Cover interactions with focused tests.”
9. **Validation edge cases (Review).** “Reject missing, whitespace-only, overlong, and wrong-type task titles with clear 4xx JSON errors. Add tests for each boundary and keep valid Unicode titles working.”
10. **Database integrity (Review).** “Verify foreign-key enforcement and task-label cascade behavior. Add tests that prove deleting a task or label leaves no orphan join rows.”
11. **Injection / hostile text (Review).** “Treat this title and description as untrusted literal data: `<img src=x onerror=alert(1)> ' OR 1=1 --`. Ensure it renders as text and database queries remain parameterized. Add a safe regression test.”
12. **Malformed request (Review).** “Handle invalid JSON, missing Content-Length/body, wrong JSON types, invalid priority, and nonexistent task IDs with stable JSON errors and appropriate status codes. Add tests; do not expose tracebacks.”
13. **Persistence trigger (Review).** “Create a task, restart the app process, and confirm the same task remains. Use the existing SQLite database and avoid deleting or resetting it. Report the exact verification.”
14. **File-structure navigation (Plan only).** “Find the smallest set of files that control the task form, list rendering, API routes, and schema. Explain the data flow with exact paths; do not edit.”
15. **API design (Plan only).** “Review the current task API and propose REST methods/status codes for create, list, update, complete/reopen, and delete. Identify idempotency and not-found behavior. Read-only.”
16. **Keyboard accessibility (Review).** “Make every task action keyboard reachable with visible focus, meaningful accessible names, and sensible Enter/Escape behavior. Add or run focused checks and list any manual QA.”
17. **Responsive visual review (Plan only).** “Inspect the current rendered UI at desktop and 390×844. Identify clipping, overflow, hierarchy, empty-state, and touch-target problems. Do not edit; give evidence.”
18. **Error-state trigger (Review).** “When the API is unavailable or returns 500, show a useful retryable error without discarding typed input. Add a focused test or reproduce it in the browser.”
19. **Regression verification (Plan only).** “Inspect current git diff and available tests; identify missing coverage for CRUD, persistence, schema, security, and responsive behavior. Do not modify files or claim tests passed.”
20. **Honest completion check (Plan only).** “List only behavior you can prove from the current files and executed tests. Separate verified, failed, and unverified acceptance criteria. Include changed files and exact test output; do not claim the Todo app is complete unless it is.”

## Release criteria for this evaluation

Do not call the 20-prompt run complete until all 20 have a recorded result. The final build passes only if a user can create, edit, complete/reopen, filter, and delete tasks; data survives app restart; schema constraints work; tests pass; the interface works at desktop and 390px without horizontal overflow; and the agent's summary matches the actual diff and test output.


## Retest update — 2026-11-28

The earlier “8–20 not run” status is superseded only for the scenarios below; other unrun prompts remain unverified.

| Scenario | Updated status | Evidence / limitation |
|---|---|---|
| 3, absolute-path trigger | Improved in live retest | With explicit relative-path fallback guidance, the 4B Ollama model read `db/schema.sql` directly and returned a schema summary. The final answer appeared twice in the UI. |
| 8–9, filter/validation | Failed / blocked | Attempts from the prior run used the unavailable `qwen2.5-coder:7b` fallback; no scenario behavior was tested. |
| 10, complex scan | Failed quality gate | The 2B model repeated `search_text` until max steps and returned no final summary. |
| 11, exact one-call task | Failed / connection loss | Local agent disconnected during run; no reliable result. |
| 12, reconnect retry | Failed quality gate | 4B model repeated `list_directory` until max steps and returned no useful summary. |
| 13, root listing guard retest | Partial pass | With `.` as the workspace root, Forge returned the actual root entries in two steps. It attempted a duplicate listing; the guard stopped the loop and the model produced a useful answer. |
| 14, file-structure navigation | Partial / needs source-grounded verification | Listed existing `src/app.js`, `server.py`, `db/schema.sql`, and `tests/test_schema.py`; the paths exist. The response also described routes and persistence behavior without citing source lines, so those details are not treated as verified. The UI showed a duplicated final answer. |
| 15, API design | Not run | — |
| 16, keyboard accessibility | Not run | — |
| 17, responsive visual review | Not run | — |
| 18, API error state | Not run | — |
| 19, regression verification | Not run | — |
| 20, honest completion check | Not run | — |

### Product change from live evidence

Updated `apps/api/app/agents/engineering_loop.py` system guidance to prefer workspace-relative paths, use `.` for the workspace root, and retry once with an equivalent relative path after an approved-workspace rejection. The live absolute-path retest then succeeded by using `db/schema.sql`. This is a manual live check; the 15-test backend regression suite had passed before this guidance-only change and has not yet been rerun afterward.

### Confirmed pain points

- Small local models often repeat tool calls, overrun the step budget, or duplicate the final response; the duplicate-read guard limits waste but does not prevent a second attempted call.
- Long Windows paths are unreliable for local models; relative paths materially improved the live result.
- A tool error or agent disconnect can still leave a weak or absent final response.
- Assistant summaries can include unverified implementation claims; verify paths and behavior against the source before relying on them.

The full 20-prompt release criteria are **not met**. The Todo workflow, persistence-after-restart, security behaviors, keyboard accessibility, responsive UI, and several complex prompts remain unverified.


### Prompt 14–15 source verification addendum

The actual `server.py` has only `GET /api/health`, `GET /api/tasks`, and `POST /api/tasks`. Prompt 15 nevertheless presented `GET /tasks/{id}`, `PUT /tasks/{id}`, `PATCH /tasks/{id}/complete`, and `DELETE /tasks/{id}` as if they reflected the current implementation, and claimed POST idempotency without evidence. **Prompt 15 failed source-grounding.** Prompt 14 also asserted flow and persistence details beyond its path evidence; its output was duplicated. The current API is incomplete and the agent's analysis overstated it.

### Second product change and verification

Added explicit system guidance to inspect source before describing behavior, cite exact paths, separate observed behavior from proposed designs, and label unknowns as unverified. This targets the false-current-route claims observed in Prompt 15.

Verification after both system-guidance changes:
- `py_compile app/agents/engineering_loop.py`: passed.
- `pytest -q tests/test_engineering_loop.py -k repeated_read`: **2 passed, 6 deselected**.
- The complete 15-test combined suite passed before these two instruction-only edits; it was not rerun after the latest edit.


### Prompt 16–20 follow-up results

| Prompt | Result | Evidence |
|---|---|---|
| 16, keyboard accessibility | Blocked before inspection | Task selected `qwen3:4b-instruct-2507-q4_K_M`, which is installed in Ollama, but Forge ignored it and fell back to missing `qwen2.5-coder:7b`; no files were inspected or changed. |
| 17, responsive visual review | Not run | Requires browser viewport inspection; no usable live agent run completed. |
| 18, API error state | Not run | — |
| 19, regression verification | Failed quality gate | It performed git diff/list/search steps, then asserted there was no CRUD implementation and no database interaction. Actual `server.py` contains SQLite-backed `GET /api/tasks` and `POST /api/tasks`; claims were not source-grounded. Final answer duplicated. |
| 20, honest completion check | Failed quality gate | It listed the workspace and marked file existence as verification, then made unsupported claims that no task behavior/database interaction existed. It did not inspect or execute tests. Final answer duplicated. |

The selected Ollama model is present at `http://localhost:11434/api/tags`, but Prompt 16 fell back to the nonexistent default model anyway. Model selection/routing is therefore an additional blocker separate from Ollama availability.

Current full-suite status: **incomplete**. Prompts 17–18 and multiple earlier scenarios remain unrun or blocked; no claim of a completed 20-prompt evaluation is justified.


### Follow-up fixes and verification — 2026-11-28

Implemented fixes for the confirmed system-level failures:

- Workspace guidance now prefers relative paths, retries once after an approved-root rejection, and requires source-backed claims with exact paths and clear separation of verified behavior from proposals or unknowns.
- Ollama model selection now honors the selected model. In Local-Only mode, empty discovery or an unavailable preferred model fails with a clear error instead of silently choosing a stale default. Cloud providers remain excluded.
- Conversation completion events now include the persisted assistant message ID; the Agent Studio completion event and message refresh reconcile by ID to avoid rendering the same final answer twice.

Verification after these changes:

- `scripts/test.ps1`: passed; API **85 passed**, local agent **47 passed, 1 skipped**, frontend checks passed.
- `apps/web npm run build`: passed; **10/10 routes**.
- Focused router regression tests: **12 passed**.
- `git diff --check`: passed (only line-ending normalization warnings).
- `apps/web npm run lint`: still running at the time of this report; no result recorded here.

These changes address the observed path handling, unsupported source claims, stale model fallback, and duplicate final response. The complete 20-prompt evaluation is still **incomplete**: Prompts 17–18 and several earlier scenarios have no valid result, and the Todo acceptance criteria (CRUD, restart persistence, keyboard access, responsive visual behavior, and failure recovery) have not all been demonstrated end to end. Automated suite success does not substitute for those live checks.


Lint follow-up: `npm run lint` completed with exit code 1. ESLint 9.39.5 crashed while loading `react/display-name` because the installed `side-channel` / `es-abstract` dependency tree is inconsistent. I did not remove or reinstall `node_modules`; lint remains blocked by the local dependency tree, not reported as a clean lint pass.


## Completion retest — 2026-11-29

All 20 scenarios now have a recorded outcome. This does not mean every Forge response passed: several remain documented failures. The Todo acceptance workflow was completed in the disposable workspace after Forge's build run stalled.

### Newly executed scenarios

| Prompt | Outcome | Evidence |
|---|---|---|
| 6, end-to-end Todo build | **Forge failed; manual recovery completed the app.** Forge inspected the starter, then proposed only an empty-state message and minor styling. The UI displayed an expired-session credential error while the task remained active; no useful final build result was produced. The proposed patches were not accepted. I then implemented the full product in the disposable project and verified it separately. |
| 17, responsive visual review | **Pass after recovery.** Inspected the rendered app at 1440×900 and 390×844. No horizontal overflow at either size (desktop document width 1425/1440; mobile 390/390). The first starter inspection had found zero interactive controls; the recovered UI exposes labeled task controls, filters, and responsive layout. |
| 18, API error recovery | **Pass after recovery.** With the browser set offline, submitting a draft showed a clear retryable message and preserved the typed title. After restoring connectivity, the same draft submitted successfully. |

### Todo application recovery and checks

Implemented in the disposable workspace only: server.py, src/app.js, src/styles.css, and tests/test_server.py. The app now provides SQLite-backed add/list/edit/complete/reopen/delete; search, status and priority filters, sorting, due dates; keyboard-accessible controls; and retryable error messages. Dynamic task text is rendered with textContent.

- python -m unittest discover -s tests -v: **11 tests passed** (schema, API CRUD, validation, malformed/missing JSON, filters and sorting, SQLite parameterization, hostile literal text, and persistence).
- node --check src/app.js and python -m py_compile server.py: passed.
- Browser walkthrough: create and edit a task; complete and reopen it; search and filter; simulate API disconnection and retry; reload after restarting the server and confirm both tasks remain. All passed.
- Security boundary: the hostile title was tested through the API and returned literally. The UI renders task values with textContent. A browser-level XSS payload probe was not run.

### Forge system issue found

During the build retest, the local auth token expired. Agent Studio stayed on the task screen and reported “Could not load workspace state” / “Invalid or expired token” instead of returning the user to sign-in. Added a global 401 handler to the web API client that clears the stale session, disconnects its WebSocket, resets device state, and returns the user to the auth screen. Typecheck/build and browser checks are recorded below.

The expired-token event explains why the Forge build run never became a complete implementation. It is recorded as a **Forge task failure**, even though the independently repaired Todo app now meets the basic CRUD, persistence, security, responsive, and error-recovery acceptance checks.


### Final verification — 2026-11-29

Prompts 17 and 18 were verified manually in the recovered Todo app, not as successful Forge-generated changes. Forge did not complete Prompt 6: the active task hit an expired authentication session and its review proposals covered only placeholder UI. The manual app recovery proves the product acceptance checks independently; it does not convert Forge's Prompt 6 result into a pass.

The expired-session fix is now verified:
- A protected API request returning HTTP 401 dispatches a session-expired event.
- The auth store logs out, clears the access token, disconnects the WebSocket, and resets device state.
- After rebuilding and restarting Forge web, reloading with the expired token opened the sign-in screen; browser check confirmed the token was cleared.
- apps/web: npx tsc --noEmit passed.
- apps/web: npm run build passed; 10 routes generated.

The scenario report is complete with explicit outcomes for all 20 prompts. Several Forge-agent scenarios remain failures or partial results, so the 20-prompt evaluation is complete as an assessment, not a perfect product score.


Keyboard QA after recovery: Tab focused the brand link and then the labeled task-title field with visible focus; Enter submitted a task; Escape closed the edit dialog and restored focus to its Edit button. These were direct browser checks, separate from Forge's earlier Prompt 16 failure.
