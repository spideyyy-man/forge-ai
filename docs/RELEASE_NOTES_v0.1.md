# FORGE AI — v0.1 Beta Release Notes (Draft)

> **Release status:** Draft — **do not tag or publish** until owner-only release actions below are completed.

## Highlights
- **Hardened Trust Boundary (Phase 1):** Authenticated user WebSockets (first-frame JWT / Bearer, impersonation blocked, cross-user approval protection), production startup secret enforcement, canonical workspace path validation (traversal, UNC, ADS, reserved names, symlink escapes, protected files), bounded & process-tree-cleaned terminal execution with end-to-end cancellation, non-destructive Git checkpoints & symlink-safe rollback, and instant device revocation teardown.
- **Dependable BYOK & Local-Only Routing (Phase 2):** Encrypted BYOK key storage, keyless local Ollama support, persisted provider validation with secret-redacted errors, strict Local-Only enforcement across both completion and streaming, provider allowlists, preferred model selection, and transparent fallback chain reporting.
- **Bounded Coding Loop (Phase 3):** Plan → inspect → propose/approve → edit → verify → bounded repair loop with persisted runs, Task API cancellation propagation, cloud-bound secret redaction on tool outputs, and model/provider surfacing.
- **Real Editing Workspace & First-Run UX (Phase 4):** Workspace file tree, diff-reviewed code editor with undo revert, approval-gated terminal with Stop cancellation, Git status/diff/checkpoint/rollback UI, First-Run Checklist, and Privacy & Troubleshooting guidance.

## Supported Configurations
- **Host OS:** Windows 10 / Windows 11 (PowerShell 5.1+ / 7+)
- **Runtime:** Node.js 20+ (22 LTS recommended), Python 3.11+ (3.12/3.13 tested), Git 2.30+
- **Database:** SQLite (`aiosqlite`) for local development; PostgreSQL 15+ for production
- **Inference:** User-owned cloud provider keys (BYOK) and/or local Ollama (`http://localhost:11434`)

## Known Limitations
1. **Terminal execution is not an OS sandbox:** Command policy, `cwd` validation, environment sanitization, output bounds, and process-tree termination are defense-in-depth, not container/Job-Object isolation.
2. **Residual OS-level filesystem TOCTOU:** Canonical validation narrows but cannot eliminate concurrent local symlink races on Windows.
3. **Unprivileged Windows symlink test skip:** Real `os.symlink` tests require Developer Mode or `SeCreateSymbolicLinkPrivilege` (exercised in Linux CI and non-privileged unit tests; Windows directory junction rollback is verified without admin privilege).
4. **Live browser E2E & keyboard QA:** Backend/local-agent unit suites, TypeScript check, and Next.js production build pass; full uninterrupted live browser edit/terminal/Git walkthrough and clean-Windows beta test remain pending.
5. **Post-v0.1 items:** API rate limiting, WebSocket replay nonces, cross-platform local agent packaging, and multi-agent swarms are intentionally deferred.

## Owner-Only Release Checklist (Unresolved)
- [ ] Choose public open-source license, add root `LICENSE`, and update `README.md` `## License` (see `docs/decisions.md` D-008).
- [ ] Reinstall `apps/web/node_modules` (`npm ci`) and confirm `npm run lint` passes locally.
- [ ] Complete uninterrupted live Windows browser smoke test + keyboard QA.
- [ ] Review combined diff, commit, push, and tag `v0.1.0-beta.1` only after the above gates pass.
