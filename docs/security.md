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

## 2. Workspace Filesystem Security *(Implemented & Tested)*

- All filesystem, Git, and terminal `cwd` paths are canonically validated against explicitly approved workspace roots (`PathValidator.resolve_and_validate`).
- Rejects null bytes/control chars, `..` traversal segments, UNC paths (`\\server\share`, `//...`), Windows device namespaces (`\\?\`, `\\.\`), Windows Alternate Data Streams (`file:stream`), Windows reserved device names (`CON`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`), and file or parent-directory symlink escapes (including nonexistent nested targets).
- Protected patterns (`.env`, `.env.*`, `*.pem`, `*.key`, `id_rsa*`, `id_ed25519*`, `*.pfx`, `*.p12`) are checked against both raw and canonical paths.
- **Residual limitation:** Canonical validation narrows but cannot eliminate OS-level TOCTOU races on Windows where `pathlib` lacks atomic `openat(..., O_NOFOLLOW)` directory-fd semantics.

## 3. Terminal Security *(Implemented & Tested — Defense-in-Depth, NOT an OS Sandbox)*

- Commands execute through the platform shell (`asyncio.create_subprocess_shell`) to preserve Windows developer workflows.
- `CommandPolicy` classifies commands across 5 risk tiers (`SAFE`, `LOW`, `MEDIUM`, `HIGH`, `CRITICAL`), evaluating chained segments (`&&`, `||`, `;`, `|`, newlines) at maximum risk and flooring redirections/subshells at `MEDIUM`.
- `CommandExecutor` validates `cwd` against `PathValidator`, strips sensitive environment variables (`SECRET`, `TOKEN`, `API_KEY`, `PASSWORD`, `DATABASE_URL`, etc.), bounds stdout/stderr capture with truncation reporting, and recursively terminates process trees (`psutil`) on timeout or end-to-end cancellation (`cancel_execution`).
- **Residual limitation:** Regex/segment classification and environment filtering are defense-in-depth, NOT an OS sandbox (containers, Job Objects, or restricted Windows tokens are out of v0.1 scope).

## 4. Credential & Privacy Security *(Implemented & Tested)*

- BYOK provider API keys are encrypted at rest with Fernet symmetric encryption and never returned in API responses after creation.
- Provider validation (`POST /api/providers/{id}/test`) sends Gemini keys via `x-goog-api-key` header (never URL query strings) and redacts secrets from all upstream error responses.
- `ModelRouter` redacts API keys from fallback errors/history and enforces strict `Local-Only` mode (hard-restricting both completion and streaming calls to local Ollama) and provider allowlists.
- `PrivacyEngine.redact_secrets()` redacts common token/key patterns from repository snapshots and tool outputs before cloud LLM transmission (defense-in-depth, not a mathematical guarantee).

## 5. Git Recovery Safety *(Implemented & Tested)*

- Checkpoints use a temporary `GIT_INDEX_FILE` + `refs/forge/checkpoints/<id>` without modifying `HEAD`, branch history, or pre-existing staged/unstaged/untracked work.
- Rollback inspects post-checkpoint paths lexically via `os.lstat` before deletion so newly added symlinks or Windows directory junctions unlink only the link itself and never delete target directories.
- Rollback to raw non-checkpoint refs refuses when uncommitted or untracked changes exist.

## 6. Network & Planned Controls

- **Implemented:** CORS restricted to configured `CORS_ORIGINS`; authenticated user & device WebSockets.
- **Planned (Post-v0.1):** Per-endpoint API rate limiting, message replay nonces, and OS-level process sandboxing.
