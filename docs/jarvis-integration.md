# JARVIS shared-memory integration

Status: implemented in the local development path; live registration/heartbeat still requires the JARVIS service to be restarted and the Forge agent registered.

## What this integration does

- Before a Forge run, the API requests approved project-scoped memory from the user's local JARVIS instance.
- The context includes a metadata-only view of other AI sessions reported by the existing Spideyy agent hooks.
- The engineering loop can call `jarvis_get_context` for a narrower follow-up search.
- After discovering a durable, verified project fact or decision, Forge can call `jarvis_propose_memory`. The proposal remains pending; it is not visible to other agents until JARVIS or the owner reviews it.
- Forge publishes `agent.started`, `task.completed`, and `task.failed` lifecycle events to JARVIS. Event payloads contain run IDs, project names, verification status and artifact metadata—not prompts or source file contents.

The bridge does not give JARVIS control of Forge's terminal, filesystem or local agent. Forge's existing approval and local-agent security boundaries remain authoritative.

## Local setup

1. Restart JARVIS so its external-agent gateway is active.
2. Register Forge AI from the JARVIS repository:

   ```powershell
   cd "D:\spideyy\Automation and Agents\Jarvis"
   .\backend\.venv\Scripts\python.exe .\integrations\python\register_forge_agent.py
   ```

   This stores the one-time agent token in Windows Credential Manager under service `jarvis-agent`, account `forge-ai`. It does not write a token into either repository.
3. Install the new Forge API dependency in its existing virtual environment:

   ```powershell
   cd "D:\HAAROON_FILES\PROGRAMMING\VIBE-CODING\forge-ai\apps\api"
   .\venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
4. Start Forge normally with `scripts\dev.ps1`. The API reads the token from Windows Credential Manager.

Default JARVIS URL: `http://127.0.0.1:8765`.

The initial bridge intentionally supports only a Forge API process running directly on the same Windows host. Docker-to-host networking is not enabled because JARVIS binds to loopback by default; do not widen JARVIS's network binding just to make this integration work. Container support should use a narrowly scoped local relay in a later phase. Do not point this integration at a public JARVIS endpoint.

## Privacy and failure behaviour

- The bridge only permits `127.0.0.1` or `localhost` over HTTP.
- Requests have a short timeout. If JARVIS is offline or unregistered, Forge continues without shared context; it does not block coding.
- JARVIS returns approved memories only. Proposed/rejected/superseded entries are excluded.
- The existing Forge `PrivacyEngine` redacts project memory before it is sent to a cloud model. `LOCAL_ONLY` continues to use only the configured local model route.
- JARVIS agent tokens are stored in Windows Credential Manager. Revocation is available through `POST /api/external-agents/forge-ai/revoke`.

## Verification

Run the focused bridge tests with:

```powershell
cd "D:\HAAROON_FILES\PROGRAMMING\VIBE-CODING\forge-ai\apps\api"
.\venv\Scripts\python.exe -m pytest -q tests\test_jarvis_bridge.py
```

A live smoke test is complete only when JARVIS has been restarted, Forge AI is registered, and a real Forge run appears in JARVIS's external agent events while retrieving approved project context.
