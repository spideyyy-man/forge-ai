# FORGE AI Security Documentation

This document describes FORGE AI's implemented security controls, known limitations, and planned hardening items. Status labels reflect verified code rather than aspirational claims.

## 1. Authentication *(Implemented & Tested)*

**User Authentication:**
- JWT access tokens (`HS256`) and bcrypt password hashing (12 rounds).
- Production startup (`ENVIRONMENT=production`, or non-dev with `DEBUG=False`) fails closed if `SECRET_KEY` is default, placeholder, or shorter than 32 characters.
- Development user seeding (`dev@forge.local`) is gated on `DEBUG=True` and non-production, and never logs plaintext passwords.
- Frontend user WebSockets (`/ws/user`, `/ws/user/{user_id}`) authenticate via first-frame `{"type": "auth", "token": "<jwt>"}` (10s timeout) or `Authorization: Bearer` header. Tokens in query strings are rejected (`1008`). Path `{user_id}` impersonation mismatches are rejected (`1008`), and message routing + `approval_decision` ownership are bound to the authenticated JWT `user.id`.

**Device Authentication:**
- Pairing uses 8-character human-readable codes (`XXXX-XXXX`, 15-minute default expiry).
- Paired devices receive a high-entropy token (`forge_dev_...`) stored only as a SHA-256 hash (`auth_token_hash`).
- Revoking a device clears `auth_token_hash`/`pairing_code`, marks `REVOKED`, and immediately closes any active agent WebSocket.

**Hardened servers** (`ENVIRONMENT=production` or `DEBUG=False`):
- Wildcard CORS and weak secrets fail startup.
- Only the first account can register unless `ALLOW_REGISTRATION=true`.
- Host-level operations that affect all users (skill import/scan by path, shared memory) return 403 unless `ALLOW_HOST_OPERATIONS=true`.

**Known gaps:** access tokens can be refreshed indefinitely and cannot be revoked; there are no roles or global request-size limit; the server can approve new agent workspaces without on-device confirmation; defaults are development defaults, so deployments must set the hardened values.

## 2. Workspace Filesystem Security *(Implemented & Tested)*

- All filesystem, Git, and terminal `cwd` paths are canonically validated against explicitly approved workspace roots (`PathValidator.resolve_and_validate`).
- Rejects null bytes/control chars, `..` traversal segments, UNC paths (`\\server\share`, `//...`), Windows device namespaces (`\\?\`, `\\.\`), Windows Alternate Data Streams (`file:stream`), Windows reserved device names (`CON`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`), and file or parent-directory symlink escapes (including nonexistent nested targets).
- Protected patterns (`.env`, `.env.*`, `*.pem`, `*.key`, `id_rsa*`, `id_ed25519*`, `*.pfx`, `*.p12`) are checked against both raw and canonical paths.
- Agent file writes use a same-directory temporary file plus atomic replacement; the final path is revalidated immediately before replacement. Edit approvals carry the previewed file SHA-256 (and existence state), and application aborts if the file changed after preview.
- **Residual limitation:** Canonical validation and atomic replacement narrow but cannot eliminate parent-directory TOCTOU races on Windows where `pathlib` lacks atomic `openat(..., O_NOFOLLOW)` directory-fd semantics.

## 3. Terminal Security *(Implemented & Tested — Defense-in-Depth, NOT an OS Sandbox)*

- Commands execute through the platform shell (`asyncio.create_subprocess_shell`) to preserve Windows developer workflows.
- `CommandPolicy` classifies commands across 5 risk tiers (`SAFE`, `LOW`, `MEDIUM`, `HIGH`, `CRITICAL`), evaluating chained segments (`&&`, `||`, `;`, `|`, newlines) at maximum risk and flooring redirections/subshells at `MEDIUM`.
- Generic verification first performs non-executing test-command discovery, then routes the exact discovered command through the shared `command_exec` approval policy before execution. Configured verification commands use the same policy resolver; the high-risk command floor still applies.
- `CommandExecutor` validates `cwd` against `PathValidator`, strips sensitive environment variables (`SECRET`, `TOKEN`, `API_KEY`, `PASSWORD`, `DATABASE_URL`, etc.), bounds stdout/stderr capture with truncation reporting, and recursively terminates process trees (`psutil`) on timeout or end-to-end cancellation (`cancel_execution`).
- **Residual limitation:** Destructive shell, PowerShell and cmd commands always require approval even when commands are set to auto. Regex/segment classification and environment filtering are defense-in-depth, NOT an OS sandbox (containers, Job Objects, or restricted Windows tokens are out of v0.1 scope).

## 4. Credential & Privacy Security *(Implemented & Tested)*

- BYOK provider API keys are encrypted at rest with Fernet symmetric encryption and never returned in API responses; responses carry only the last four characters (`key_hint`, omitted for keys under 12 characters).
- A stored key is bound to its endpoint: `PATCH /api/providers/{id}` refuses a new `base_url` unless the key is supplied again, and a new key or URL clears the verified status.
- Provider validation (`POST /api/providers/{id}/test`) sends Gemini keys via `x-goog-api-key` header (never URL query strings) and redacts secrets from all upstream error responses.
- `ModelRouter` redacts API keys from fallback errors/history and enforces strict `Local-Only` mode (hard-restricting both completion and streaming calls to local Ollama) and provider allowlists.
- `PrivacyEngine.redact_secrets()` redacts common token/key patterns from repository snapshots and tool outputs before cloud LLM transmission (defense-in-depth, not a mathematical guarantee).

## 5. Git Recovery Safety *(Implemented & Tested)*

- Checkpoints use a temporary `GIT_INDEX_FILE` + `refs/forge/checkpoints/<id>` without modifying `HEAD`, branch history, or pre-existing staged/unstaged/untracked work.
- Rollback inspects post-checkpoint paths lexically via `os.lstat` before deletion so newly added symlinks or Windows directory junctions unlink only the link itself and never delete target directories.
- Rollback to raw non-checkpoint refs refuses when uncommitted or untracked changes exist.
- Rolling back to a checkpoint also removes work done after it, so the agent snapshots the folder first and refuses to proceed if it cannot (`undo_checkpoint_id`).
- Rollback never enters or deletes a folder that has its own `.git`, so a separate project nested in the workspace survives.
- A folder without Git history cannot be edited until the user approves `git init`. It creates an empty first commit and refuses when an outer repository already tracks files in that folder. Folders created by Forge are initialised after the user confirms creating them.
- Review mode forces approval for edits, commands and Git writes. File reads follow the user's own approval setting; path containment and protected-file rules always apply.
- Live preview renders project files in an iframe with `sandbox="allow-scripts allow-forms allow-modals"` (no same-origin) and a policy that blocks all network requests. Its messages are accepted only from that frame and used as plain text; an error report, or an element you point at, fills the draft but never sends it. Element messages are ignored unless you turned pointing on.
- `free_only` on an OpenRouter account limits routing to `:free` models and fails when none is available instead of using a paid one. Other providers' free tiers are enforced by the provider, not by Forge.

## Auditor

- Has no tools. Its input (diff, command results) is treated as untrusted data and secrets are redacted before cloud calls.
- Local-Only projects audit with Ollama only.
- A model reviewing a model can miss problems or be misled by file content; approval prompts, not the auditor, are the control.

## 6. Network & Planned Controls

- **Implemented:** CORS restricted to configured `CORS_ORIGINS`; authenticated user & device WebSockets. Device WebSockets negotiate protocol v1 (legacy v0 remains temporarily supported); v1 frames carry a validated envelope and durable message IDs. Server and local-agent outboxes encrypt payloads at rest, receivers persist inbox receipts and ACK processing outcomes, and reconnect replay is restricted to an explicit idempotent-message allowlist. Attempted non-replay-safe messages without ACKs become `UNCERTAIN` and are not automatically re-executed. Device tool responses remain bound to authenticated-device pending correlations, and execution-stream recipients are derived from the device's database owner rather than payload-supplied user IDs.
- Cancellation fails any pending approval for the same conversation immediately; approval waits remain fail-closed.
- **Planned (Post-v0.1):** Per-endpoint API rate limiting, message replay nonces, and OS-level process sandboxing.
- File edits are fail-closed when a pre-write Git checkpoint cannot be created: Forge refuses the write and returns an actionable error instead of relying only on post-write undo buffers. This requires an initialized, usable Git repository for write-enabled engineering tasks.
- The local-agent acceptance suite exercises a real temporary Git repository through checkpoint, preview, hash-bound apply, and rollback; it is not a substitute for a full browser/device/provider deployment smoke test.
