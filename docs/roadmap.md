# FORGE AI — Roadmap

**Planning basis:** free-first, self-hostable, BYOK coding agent for small-to-medium projects.  
**Rule:** milestones are acceptance gates, not calendar promises. Do not mark a milestone complete because its UI exists.

## Release philosophy

Ship a narrow end-to-end coding workflow that is safe and understandable. Do not expand into swarms, advanced code intelligence, or broad provider marketing until a new user can complete a real task and recover from mistakes.

## Phase 0 — Repository and release foundations

- [ ] Decide the public open-source license and add a root `LICENSE`. *(Owner decision required — see `docs/decisions.md` D-008.)*
- [ ] Resolve the README's current private/all-rights-reserved statement. *(Blocked on owner license decision D-008.)*
- [x] Make setup instructions accurate for Windows PowerShell. *(Updated `README.md` with PowerShell-native `Copy-Item` and script paths.)*
- [x] Reconcile documented scripts with files that actually exist; add the missing test script or remove the reference. *(Added and verified `scripts/test.ps1`.)*
- [x] Define supported Windows version, Node.js, Python, database, and Git versions. *(Documented in `README.md` and `docs/RELEASE_NOTES_v0.1.md`.)*
- [x] Add a clear configuration reference and safe example environment files. *(Added `docs/configuration.md`, `apps/web/.env.example`, and `services/local-agent/forge-agent.example.toml` alongside `apps/api/.env.example`.)*
- [x] Separate development defaults from production-safe configuration. *(Implemented+tested: `Settings.validate_security_settings()` fails closed on default/placeholder/short `SECRET_KEY` in production and disables dev-user seeding.)*
- [x] Establish CI for frontend lint/type/build, backend/local-agent tests, and the standalone Skill Intelligence package. *(`.github/workflows/ci.yml` now installs the `forge-skill-intelligence` package and runs its dedicated pytest suite; the Windows `scripts/test.ps1` runner covers the same package.)*

**Exit gate:** a clean clone can be installed using only documented instructions; no production secret or insecure default is required. *(Blocked on owner license decision D-008 and clean-clone CI run.)*

## Phase 1 — A reliable local workspace agent

- [x] Complete device pairing, authentication, revocation, reconnect, and heartbeat handling. *(Implemented+tested: 8-char pairing codes, expiry, hashed tokens, instant live WebSocket teardown on revocation, reconnect backoff, auth timeout.)*
- [x] Validate workspace roots and every path operation, including symlink and protected-file cases. *(Implemented+tested: canonical containment, traversal/UNC/ADS/reserved-name rejection, file & ancestor symlink escape checks, protected patterns on raw & canonical paths. Note: real `os.symlink` test skipped on unprivileged Windows; covered by non-privileged unit test and Linux CI.)*
- [x] Ensure file reads/writes are scoped, size-limited, auditable, and return clear errors. *(Implemented+tested across `FileSystemOperations`.)*
- [x] Implement safe file editing with before/after diff data. *(Implemented+tested: `apply_edit` with unified diff + dry-run preview; `revert_file` undo buffer.)*
- [x] Add command approval, execution timeout, output limits, cancellation, and process cleanup. *(Implemented+tested: 5-tier chaining-aware policy, `cwd` validation, sanitized env, bounded stdout/stderr, recursive `psutil` process-tree kill, end-to-end `cancel_execution`. Note: defense-in-depth, not an OS sandbox.)*
- [x] Make Git status/diff/checkpoint/rollback reliable and preserve pre-existing changes. *(Implemented+tested: non-destructive temp-index snapshots under `refs/forge/checkpoints/<id>`, symlink/junction-safe rollback preserving pre-existing staged, unstaged, and untracked work.)*
- [x] Add focused security tests for all local tools. *(44 passing tests across `test_path_security.py`, `test_terminal_security.py`, `test_git_safety.py`, `test_editing.py`, `test_agent.py`, `test_indexing.py`.)*

**Exit gate:** local agent can safely inspect, edit, test, and restore a throwaway repository while rejecting unauthorized paths and risky commands. *(Implemented & verified by automated suites; awaiting final owner/reviewer sign-off.)*

## Phase 2 — Dependable model and provider layer

- [x] Implement one complete BYOK provider setup and validation flow. *(Implemented+tested across `/models` and `/api/providers`: encrypted BYOK cloud keys + keyless local Ollama, persisted `is_validated`/`last_validated_at`.)*
- [x] Keep credentials out of browser responses, logs, and error payloads. *(Implemented+tested: `ProviderResponse` omits keys, Gemini uses `x-goog-api-key` header, `_sanitize_provider_error` and `_redact_router_error` redact secrets.)*
- [x] Reconcile the provider list in the UI, README, registry, and backend. *(Reconciled `README.md`, `apps/web/src/app/models/page.tsx`, and backend `ProviderType` / `providers.py`.)*
- [x] Enforce provider allowlists and user model selection. *(Implemented+tested: `allowed_providers` and `preferred_model` enforced in `ModelRouter._resolve_candidates`.)*
- [x] Implement explicit fallback rules for provider errors/rate limits. *(Implemented+tested: key rotation on 429 + sequential failover strictly within allowed providers and privacy mode.)*
- [x] Enforce Local-Only routing with tests proving no cloud call occurs. *(Implemented+tested for BOTH `execute_completion` and `stream_completion`.)*
- [x] Add transparent model/provider/latency/fallback reporting. *(Implemented+tested: router and engineering loop return `model_used`, `provider`, `latency_ms`, `fallback_attempts`, and sanitized `fallback_chain`.)*
- [x] Add budget and context controls before broad automatic routing. *(Implemented+tested: `_apply_context_budget(messages, max_context_chars)` in `ModelRouter`.)*

**Exit gate:** user can configure a provider, run a real request, see which model answered, and prove that Local-Only does not contact cloud providers. *(Unit/API verified; live real-LLM provider request still recommended during beta walkthrough.)*

## Phase 3 — End-to-end coding loop

- [ ] Connect Agent Studio prompt submission to the task API. *(Partial: Agent Studio uses `/api/conversations/{id}/messages` + `run_store`; full Task API unification deferred.)*
- [x] Build structured plans from actual repository inspection. *(`planner_node` asks the configured model for a bounded JSON plan grounded in the current repository context; it treats repository text as untrusted reference data and records whether the plan came from the model or a safe fallback checklist.)*
- [x] Add plan review and explicit approval before consequential edits. *(Implemented+tested: every write/command/commit is approval-gated over WebSocket and REST; fail-closed on disconnect/timeout.)*
- [x] Retrieve relevant files only; apply ignore and privacy policies before provider transmission. *(Implemented+tested: on-demand tool reads + `PrivacyEngine.redact_secrets()` applied to `repo_context` and tool outputs before cloud transmission.)*
- [x] Apply edits through local-agent tools and return exact diffs. *(Implemented+tested: `apply_edit` unified diffs shown for approval.)*
- [x] Execute selected tests/builds and capture real output/exit codes. *(Implemented+tested: `verification_node` runs real `run_tests` and captures stdout/stderr/exit code.)*
- [x] Implement bounded repair attempts based on real diagnostics. *(Implemented+tested: test failure fed back as `repair_context`, bounded by `max_retries`.)*
- [x] Add cancellation, disconnect recovery, task status persistence, and useful error states. *(Implemented+tested: persisted `agent_runs` replay, `POST /api/tasks/{id}/cancel` signals `connection_manager.request_cancel()`, and workspace terminal supports end-to-end `cancel_execution`.)*
- [x] Report changed files, commands, model/provider, verification, and remaining issues. *(Implemented+tested: loop returns `modified_files`, `executed_commands`, `model_used`, `provider`, `fallback_attempts`, and verification status.)*

**Exit gate:** a user can ask FORGE to implement a small feature in a real project, review the plan and diff, run tests, and receive a truthful result. *(Unit-tested with fakes; live paired-agent + real LLM E2E run still pending.)*

## Phase 4 — Recovery, UX, and onboarding

- [x] Implement safe Git checkpoints and rollback with pre-existing-work protection. *(Implemented+tested: non-destructive snapshot checkpoints + symlink/junction-safe rollback preserving pre-existing staged, unstaged, and untracked work; surfaced in `/workspace` with explicit rollback confirmation.)*
- [x] Replace placeholder workspace file tree/editor/terminal with real data. *(Implemented+tested at API/unit/typecheck/build level: `/workspace` wired to `/api/workspaces/{id}/*` with real file tree, diff-reviewed edit + undo revert, approval-gated terminal with end-to-end Stop cancellation, and Git status/diff/checkpoints. Full uninterrupted live browser walkthrough still pending.)*
- [x] Complete provider settings and credential validation UI. *(Implemented+tested: `/models` supports BYOK cloud providers + keyless local Ollama, enable/disable toggles, persisted `is_validated`/`last_validated_at`, and secret-redacted validation errors.)*
- [x] Replace fake/inactive project intelligence claims with implemented functionality or remove the claims. *(`/intelligence` is wired to real local-agent symbol index endpoints; overstated Dashboard claims replaced with truthful descriptions.)*
- [x] Add clear onboarding, connection status, privacy explanation, and troubleshooting. *(Added live-data First-Run Checklist, Privacy & Troubleshooting card, and fixed sidebar live `is_connected` indicator.)*
- [x] Add empty, loading, error, disconnected, denied, and interrupted states. *(Implemented across `/workspace`, `/models`, and `/intelligence`.)*
- [ ] Test keyboard accessibility and responsive layouts. *(Partial: ARIA labels, keyboard shortcuts, and `390x844` zero-overflow mobile tabs verified; full interactive keyboard QA still pending.)*

**Exit gate:** a first-time user can understand and operate the core product without developer intervention. *(Partial Live E2E — remaining: uninterrupted live `/workspace` edit/terminal/Git browser walkthrough and keyboard QA. Fresh Windows checks on Node 22.23.4: clean `npm ci` passes; `npm audit` reports 0 vulnerabilities; `npm run lint` exits 0 with 55 warnings and no errors; `npx tsc --noEmit` passes; `npm run build` passes. The lint warnings remain a quality backlog; live browser E2E and keyboard QA are not certified.)*

## Phase 5 — Public beta

- [ ] Run end-to-end tests on a clean Windows environment. *(Blocked on owner clean-machine / CI test run.)*
- [x] Perform threat-model review and dependency/security review. *(Reconciled `docs/security.md` with verified controls and documented residual risks/limitations.)*
- [x] Test malicious repository instructions and prompt-injection attempts. *(Implemented+tested in `apps/api/tests/test_phase5_beta_hardening.py` + `SYSTEM_INSTRUCTIONS` hardening.)*
- [x] Test provider outages, rate limits, local-agent disconnects, and interrupted writes. *(Implemented+tested across `test_phase5_beta_hardening.py`, `test_provider_routing_phase2.py`, `test_cancellation.py`, and `test_workspace_tools_api.py`.)*
- [x] Verify no secrets appear in logs, audit records, browser responses, or test artifacts. *(Implemented+tested across `test_startup_security.py`, `test_provider_validation.py`, `test_provider_routing_phase2.py`, and `test_phase3_loop_privacy_and_tasks.py`.)*
- [x] Publish known limitations and supported configurations. *(Documented in `docs/RELEASE_NOTES_v0.1.md`, `docs/security.md`, and `README.md`.)*
- [x] Add issue templates, contribution instructions, and release notes. *(Added `.github/ISSUE_TEMPLATE/bug_report.md`, `.github/ISSUE_TEMPLATE/feature_request.md`, and `docs/RELEASE_NOTES_v0.1.md` alongside existing `CONTRIBUTING.md`.)*
- [ ] Tag a version only after the v0.1 exit criteria pass. *(Owner-only release action; blocked on D-008 license choice, clean-Windows E2E/keyboard QA, and triage of the 55 non-fatal frontend lint warnings.)*

**Exit gate:** an external developer can install, use, understand, and safely report issues against the release.

## Post-v0.1 — Agent Control Plane Foundation

**Architecture source:** [docs/agent-control-plane.md](agent-control-plane.md). The control plane governs external runtimes; it does not replace their native execution engines.

- [x] Add persistent, user-scoped agent identity and adapter version registration.
- [x] Define validated capability declarations for tools, streaming, cancellation, resume, workspace access, and execution modes.
- [x] Add user-authenticated heartbeat and availability lifecycle.
- [x] Enforce unique agent keys per owner, cross-user isolation, duplicate rejection, and soft-disable semantics.
- [ ] Define and implement the versioned task/event adapter protocol (launch, stream, cancel, resume, recovery). *(Partial: native Device WebSocket v1 negotiation, encrypted durable inbox/outboxes, ACKs, duplicate suppression, conservative reconnect replay, operator reconciliation, and Agent Studio execution-event replay cursors are implemented. Device-level event acknowledgements and external runtime adapters remain.)*
- [ ] Integrate one real external runtime end-to-end without bypassing its native approval or sandbox controls.
- [ ] Add durable assignment, event replay cursors, timeout detection, and automated recovery semantics before multi-agent parallelism. *(Execution event cursors are now generation-pinned and replayed by Agent Studio on reconnect/gaps; Playwright fault-injection tests verify gap fill, deduplication, and generation reset; a loopback integration test verifies the real FastAPI HTTP/WebSocket path and file-backed database across an abrupt TCP disconnect. Uncertain transport receipts have an explicit human reconciliation path; automated side-effect recovery is intentionally not claimed.)*

**Current implementation boundary:** registry, capability discovery, heartbeat, and disable are implemented and API-tested. External process launch and task dispatch are not implemented yet.

## Post-v0.1 — Forge Intelligence Program

**Architecture source:** [docs/forge-intelligence-spec.md](forge-intelligence-spec.md). This is a staged target, not a claim that the capabilities are already implemented. Preserve the v0.1 exit gates above; do not let advanced intelligence work destabilize the dependable core.

1. **I-1 — Routing correctness and telemetry:** verify model IDs/capabilities; preserve hard privacy/provider/capability/budget filters; classify task categories; expose per-call routing traces; establish fixed-model baselines.
2. **I-2 — Hybrid Skill Intelligence:** curated built-in skills + user-created skills + reviewed community imports; progressive disclosure; provenance/trust/version metadata; imported scripts remain behind normal tool approval.
3. **I-3 — Hybrid Project Map maintenance:** watcher/Git-driven incremental updates plus periodic full reconciliation; provenance, freshness, parser coverage, and recovery states.
4. **I-4 — Graph-aware retrieval:** symbol/reference/dependency relationships, API/data/UI contracts, lexical + semantic retrieval, evidence-grounded context assembly and impact-based test selection.
5. **I-5 — Adaptive escalation and Quality Intelligence:** evidence-based model escalation, bounded recovery budgets, reviewer/verification stages only where benchmarks show benefit, and AUTO comparison against fixed-model baselines.
6. **I-6 — Advanced coordination:** consider parallel specialist agents only after single-agent state, file-conflict control, cancellation, auditability, and recovery are robust.

**Owner decisions accepted:** D-010 Adaptive AUTO routing; D-011 Hybrid Skills; D-012 Hybrid Project Map. See `docs/decisions.md`.

**Program rule:** each stage needs focused tests and a measurable exit gate. Prioritize correctness and task success over model count, agent count, or UI complexity.

## Priority rule

When choosing the next task, prefer work that closes a gap in the real user journey or reduces a security/reliability risk. Defer features that only make the product look more autonomous.
