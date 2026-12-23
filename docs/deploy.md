# FORGE AI — Self-hosting

**Status: Partial.** The compose configuration validates, but the images have **not** been
built or run with Docker (see *Verification*).

One Docker host runs PostgreSQL, a one-shot migration job, the API and the web app.
The local agent (`services/local-agent`) is not part of this: each user runs it on the
machine that holds their code.

## Requirements

Docker Engine or Docker Desktop with Compose v2.

## Deploy

1. Create the settings file in the repository root and fill in `POSTGRES_PASSWORD` and
   `SECRET_KEY` (each: `openssl rand -hex 32`). There are no defaults; compose stops if
   either is empty.
   ```bash
   cp .env.example .env
   ```
2. Start:
   ```bash
   docker compose --env-file .env -f infrastructure/docker-compose.yml up -d --build
   ```
3. Open <http://localhost:3000> and register your account. On a hardened server only the first
   account can sign up.

The same command upgrades after `git pull`; migrations run before the API starts. Take a
backup first.

Status and logs:
```bash
docker compose --env-file .env -f infrastructure/docker-compose.yml ps
docker compose --env-file .env -f infrastructure/docker-compose.yml logs -f api
```
Health: `GET /api/health` (process), `GET /api/health/db` (database).

## Exposing it

Ports are bound to `127.0.0.1`. Before exposing them:

- **Registration** closes after the first account. Register before exposing the server.
  `ALLOW_REGISTRATION=true` lets anyone who can reach the API sign up.
- Put a TLS reverse proxy in front (it must forward WebSocket upgrades for `/ws/`). Then set
  `NEXT_PUBLIC_API_URL=https://HOST/api`, `NEXT_PUBLIC_WS_URL=wss://HOST/ws/user` and
  `CORS_ORIGINS=["https://WEB_HOST"]`, and rerun the deploy command (the URLs are compiled
  into the web bundle).
- Behind a proxy, set `FORWARDED_ALLOW_IPS` to the address the API sees the proxy as
  (usually the compose network gateway). Otherwise all users share one login-throttle
  source address.
- `ALLOW_HOST_OPERATIONS` is off: host-level skill installs and scans are refused. Turning it
  on affects every user of the server.
- Local agents on other machines need `url = "wss://HOST/ws/agent"` in
  `forge-agent.toml`.

## Backup and restore

Back up the database **and** `.env`: without the same `SECRET_KEY`, stored provider keys
cannot be decrypted. The commands below assume:
```bash
alias dc='docker compose --env-file .env -f infrastructure/docker-compose.yml'
```

Backup (`pg_dump` is consistent while the app runs). The file is written inside the
container and then copied out, which also works from PowerShell:
```bash
dc exec postgres pg_dump -U forge -d forge_ai -Fc -f /tmp/forge.dump
dc cp postgres:/tmp/forge.dump ./forge.dump
dc cp api:/home/forge/.forge ./forge-state      # skill library and imported skills
```

Restore (replaces the current database):
```bash
dc stop api web
dc cp ./forge.dump postgres:/tmp/forge.dump
dc exec postgres dropdb -U forge --force forge_ai
dc exec postgres createdb -U forge forge_ai
dc exec postgres pg_restore -U forge -d forge_ai --exit-on-error /tmp/forge.dump
dc up -d
```

To roll back a bad upgrade, check out the previous commit, restore the pre-upgrade backup
and rebuild. Do not use `alembic downgrade`: it fails on PostgreSQL.

`dc down` keeps data. `dc down -v` **deletes** it.

## Limits

- **One API process only.** Do not add workers or replicas. User and device sockets, pending
  approvals, tool-call replies and cancel signals live in process memory, so on a second worker
  Cancel would not stop a run and approvals could not be answered. The durable event ledger
  and replay do work across processes. A restart interrupts running tasks.
- The Content-Security-Policy allows inline scripts (no nonces).
- Redis is not used.

## Changes from the earlier compose file

The development compose file (fixed passwords, published Postgres, `--reload`) was
replaced. Its volume is left untouched. For local development use SQLite or your own
PostgreSQL via `apps/api/.env`.

## Verification

Verified on Windows without a Docker daemon:

- `docker compose config` succeeds, and fails when a required secret is empty.
- On PostgreSQL 17: `alembic upgrade head` (again after all changes), then register, login and authenticated reads against the API in
  production mode, using the image's directory layout.
- A standalone web build (copy of the working tree) serves the security headers; four pages
  loaded in Chromium with the backend unreachable logged no CSP violations.
- The API smoke run predates later concurrent API hardening changes; rerun after merging.

Not verified: image builds, container start, healthchecks, signed-in pages under the CSP, the new CI jobs, backup/restore commands, TLS proxy setup.
