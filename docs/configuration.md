# FORGE AI — Configuration Reference

This document summarizes all runtime configuration variables across the three FORGE AI services and distinguishes **local development defaults** from **production-safe requirements**.

## 1. Backend API (`apps/api/.env`)

Copy `apps/api/.env.example` to `apps/api/.env` for local runs.

| Variable | Dev Default | Production Requirement | Purpose |
|----------|-------------|------------------------|---------|
| `ENVIRONMENT` | `development` | `production` | Controls startup secret enforcement and dev-user seeding. |
| `DEBUG` | `true` | `false` | Enables dev table auto-creation and local dev user seeding (blocked when `ENVIRONMENT=production`). |
| `SECRET_KEY` | Dev placeholder | **Required, >= 32 random chars** | Signs JWTs and derives Fernet key if `ENCRYPTION_KEY` is unset. Startup **fails closed** in production if default, placeholder, or `< 32` chars. |
| `ENCRYPTION_KEY` | Derived from `SECRET_KEY` | Optional 44-char Fernet key | Dedicated symmetric key for encrypting stored BYOK provider API keys. |
| `DATABASE_URL` | `postgresql+asyncpg://...` (or SQLite `sqlite+aiosqlite:///./forge.db`) | Managed Postgres TLS URL | Async SQLAlchemy DSN (`postgres://` and `sslmode=require` are normalized automatically). |
| `CORS_ORIGINS` | `["http://localhost:3000", ...]` | Exact frontend origin(s) | Allowed browser origins: JSON list or comma-separated. `*` is rejected outside development. |
| `ALLOW_HOST_OPERATIONS` | unset (`false`) | `false` unless required | Server-host skill install/scan and shared memory. Always allowed in development. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` | `60`–`1440` | JWT access token lifetime. |
| `PAIRING_CODE_EXPIRE_MINUTES` | `15` | `5`–`15` | Lifetime of one-time device pairing codes (`XXXX-XXXX`). |
| `DEVICE_HEARTBEAT_TIMEOUT_SECONDS` | `60` | `60` | Agent heartbeat timeout threshold. |

Docker deployments read the root `.env` instead (copy `.env.example`); see [deploy.md](deploy.md).

## 2. Web Frontend (`apps/web/.env.local`)

Copy `apps/web/.env.example` to `apps/web/.env.local`.

| Variable | Default | Purpose |
|----------|---------|---------|
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000/api` | REST API base URL. |
| `NEXT_PUBLIC_WS_URL` | `ws://localhost:8000/ws/user` | User WebSocket base URL (JWT sent in first frame, never query string). |

## 3. Local Workspace Agent (`services/local-agent/forge-agent.toml`)

Copy `services/local-agent/forge-agent.example.toml` to `services/local-agent/forge-agent.toml`.

- `[server].url`: Backend agent WebSocket URL (`ws://localhost:8000/ws/agent` or `wss://...`).
- `[agent].device_id` / `auth_token`: Populated during pairing (`python run.py --pair <CODE> --device-id <ID>`). Never commit.
- `[workspaces].approved`: Explicit list of absolute folder paths the local agent is allowed to access. All filesystem, terminal `cwd`, and Git operations are canonically confined to these roots.
- `[security].terminal_timeout` & `protected_patterns`: Command timeout (seconds) and glob patterns blocked from read/write/edit/delete (`.env`, `.env.*`, `*.pem`, `*.key`, SSH keys, etc.).
