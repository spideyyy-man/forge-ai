# FORGE AI

> Your personal autonomous software engineer.

A self-hostable, BYOK (Bring Your Own Key) autonomous AI coding agent platform with hybrid cloud/local model routing (including strict Local-Only mode via Ollama), Multi-Tab Studio, Full Stack project workstream scoping, real local filesystem access, approval-gated diffs and terminal execution, non-destructive Git checkpoints, and persistent project memory.

## Key Capabilities

- **Multi-Tab Studio:** Run multiple coding sessions concurrently in isolated tabs (per-tab project context, Full Stack work mode, agent mode, preferred model, drafts, streaming output, approvals, and cancellation) with user-scoped persistence and `?c=` deep-link restore.
- **Full Stack Project Context:** Configure `frontend` and `backend` workstream paths, role instructions, build/test command guidance, and shared project memory; switch between `Full Stack`, `Frontend`, and `Backend` modes per tab.
- **Approval-Gated Local Execution:** Every file edit, shell command, and Git commit is previewed as a reviewable diff or command card before touching disk.
- **BYOK & Local-Only Routing:** Use your own cloud provider keys or local Ollama models with strict provider allowlist enforcement (never silently falling back to unconfigured cloud providers).

- **Planner, builder, auditor:** A plan is drafted from your code, the builder makes approval-gated changes, and an auditor reviews the diff and can send it back once. The auditor uses a different model when you have one, has no tools, and can be switched off. Its verdict is advice, not a guarantee.
- **Free to start:** Models opens with providers that offer free keys, chat works as soon as one is added, and a new OpenRouter key uses free models only until you change it.
- **Knows your free limits:** Shows how many free requests are left today (exact for OpenRouter and Groq; Google does not share its number), waits out short per-minute limits, and moves to another model when a day's quota is gone.
- **Live preview:** A plain HTML/CSS/JS page appears beside the chat and refreshes as changes are approved. Point at a part of it to ask for a change, view it at phone width, or download it as one file. It is sealed off from Forge and the internet. Pages that need a build or a dev server are not run.
- **You stay in control:** Plan only (writes blocked), then "Build this plan"; Review mode asks before every change and command (reading follows your approval settings); say why when you reject; Stop at any time; undo a run, and undo that undo.
- **Audit on demand:** One click reviews your uncommitted changes without modifying them.

## Architecture

FORGE AI consists of three independent systems:

1. **Web Application** (`apps/web/`) — Next.js frontend providing the user interface
2. **Cloud Backend** (`apps/api/`) — FastAPI backend for agent orchestration, model routing, and session management
3. **Local Workspace Agent** (`services/local-agent/`) — Python service running on your machine for filesystem access, terminal execution, and git operations

## Quick Start

### Prerequisites (Supported Development Environment)

- Windows 10/11 (PowerShell 5.1+ or PowerShell 7+)
- Node.js 20+ (22 LTS recommended)
- Python 3.11+ (3.12 / 3.13 tested)
- SQLite (local dev default via `aiosqlite`) or PostgreSQL 15+
- Git 2.30+

### Development Setup (Windows PowerShell)

```powershell
# 1. Clone and enter repository
cd forge-ai

# 2. Setup and start the backend
cd apps/api
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env (set a strong SECRET_KEY for production; see docs/configuration.md)
alembic upgrade head
python run.py

# 3. Setup and start the frontend (new terminal)
cd apps/web
Copy-Item .env.example .env.local
npm install
npm run dev

# 4. Setup and start the local agent (new terminal)
cd services/local-agent
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item forge-agent.example.toml forge-agent.toml
# Pair from the web UI, then run:
python run.py --config forge-agent.toml
```

See [docs/configuration.md](docs/configuration.md) for development defaults vs. production-safe configuration, and [docs/deploy.md](docs/deploy.md) to host it on Render or self-host with Docker Compose.

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/spideyyy-man/forge-ai)

### Development Scripts

```powershell
# Run all services
.\scripts\dev.ps1

# Run API, local-agent, Skill Intelligence, and frontend typechecks (-Build and -Lint optional)
.\scripts\test.ps1

# Run frontend unit tests (Node 22+)
cd apps/web
node --experimental-strip-types --test src/lib/__tests__/*.test.mjs

# End-to-end run with a scripted model: API, local agent, approvals, audit, undo.
# Isolated and offline; needs no key. Add --ui to drive the web app in a browser
# (set E2E_CHANNEL=chrome to use installed Chrome instead of Playwright's browser).
apps\api\venv\Scripts\python.exe scripts\e2e\run.py

# Setup development environment
.\scripts\setup.ps1
```

## Project Structure

```
forge-ai/
├── apps/
│   ├── web/                  # Next.js web application
│   └── api/                  # FastAPI backend
├── services/
│   └── local-agent/          # Windows local workspace agent
├── packages/
│   └── shared-types/         # Shared TypeScript types
├── infrastructure/           # Docker, deployment configs
├── docs/                     # Documentation
├── scripts/                  # Development scripts
└── tests/                    # Integration tests
```

## Supported Model Providers

Providers supported in the backend (`ProviderType`), Model Control Center (`/models`), and router (`LiteLLM` + Ollama):

| Provider | Auth / Mode | Notes |
|----------|-------------|-------|
| Ollama (Local) | Keyless local HTTP | Fully local inference; enforced in Local-Only mode |
| Google Gemini | BYOK API key (`x-goog-api-key`) | Cloud provider |
| Groq | BYOK API key | Cloud provider |
| NVIDIA NIM | BYOK API key | Cloud provider |
| Cerebras | BYOK API key | Cloud provider |
| DeepSeek | BYOK API key | Cloud provider |
| OpenRouter | BYOK API key | Cloud gateway |
| Mistral AI | BYOK API key | Cloud provider |
| Anthropic | BYOK API key | Cloud provider |
| OpenAI | BYOK API key | Cloud provider |
| GitHub Models | BYOK GitHub token | Retired by GitHub on 30 July 2026; no longer offered on the Models page |
| SambaNova | BYOK API key | Cloud provider |
| Custom / OpenAI-compatible | Base URL + optional key | Self-hosted or proxy endpoints |

> BYOK cloud providers may bill usage to your own provider account. Local inference depends on local hardware and installed Ollama models.

## Security

- All filesystem access is canonically confined to explicitly approved workspace directories (with traversal, UNC, ADS, symlink-escape, and protected-file checks)
- Terminal commands are classified by risk level, approval-gated, environment-sanitized, output-bounded, and cleaned up by process tree on timeout/cancellation (defense-in-depth, not an OS sandbox)
- API keys are encrypted at rest (Fernet) and never returned to the browser or leaked in validation errors
- User and device WebSockets require authentication; devices can be revoked with immediate live socket teardown
- Non-destructive Git checkpoints and symlink-safe rollback preserve pre-existing staged, unstaged, and untracked user work
- Audit logging for security-relevant local operations

## License

Private — All rights reserved. *(Open-source license selection is an open owner decision — see `docs/decisions.md` D-008 before public release.)*
