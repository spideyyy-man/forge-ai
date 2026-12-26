"""Real end-to-end coding run: API, local agent, approvals, checkpoint, switching, usage.

Everything is isolated (temporary database, home folder and workspace) and uses a scripted
model, so it needs no key and touches nothing of yours. Run from the repository root:

    apps/api/venv/Scripts/python.exe scripts/e2e/run.py [--keep] [--ui]

--ui drives the web app in a browser instead of the API checks (needs apps/web installed).
--real MODEL builds the quiz-game idea with a real model from the Ollama on this machine.
"""
import asyncio
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import websockets

ROOT = Path(__file__).resolve().parents[2]
API_PORT, MODEL_PORT, WEB_PORT = 8317, 8399, 3220
BASE = f"http://127.0.0.1:{API_PORT}"


def venv_python(service: str) -> str:
    found = ROOT / service / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return str(found) if found.exists() else sys.executable


def wait_for(check, what: str, seconds: int = 90):
    end = time.time() + seconds
    while time.time() < end:
        try:
            value = check()
            if value:
                return value
        except (httpx.HTTPError, OSError):
            pass
        time.sleep(0.5)
    raise AssertionError(f"Timed out waiting for {what}")


async def drive(client, token, user_id, conversation_id, content, approve=lambda proposal: True, quiet_limit=240, **extra):
    """Send one task and answer approvals until the run ends. Returns every event seen."""
    events = []
    # Like a browser, send no pings: a slow cold start must not make the client hang up.
    async with websockets.connect(f"ws://127.0.0.1:{API_PORT}/ws/user/{user_id}", ping_interval=None) as socket:
        await socket.send(json.dumps({"type": "auth", "token": token}))
        assert json.loads(await socket.recv())["type"] == "auth_success"
        client.post(f"/api/conversations/{conversation_id}/messages",
                    json={"content": content, "role": "user", **extra}).raise_for_status()
        while True:
            event = json.loads(await asyncio.wait_for(socket.recv(), timeout=quiet_limit))
            events.append(event)
            if event.get("type") == "approval_request":
                decision = approve(event["proposal"])
                if decision is None:  # press Stop instead of answering
                    await socket.send(json.dumps({"type": "cancel", "conversation_id": conversation_id}))
                else:
                    note = decision if isinstance(decision, str) else None
                    await socket.send(json.dumps({
                        "type": "approval_decision", "approval_id": event["approval_id"],
                        "conversation_id": conversation_id, "approved": decision is True, "note": note}))
            if event.get("event_type") in ("completion", "error"):
                return events


QUIZ = ("Build a 10-question quiz game with a score and a play-again button. Plain HTML, CSS and JavaScript in "
        "index.html, no external libraries. Make it work well on phones.")  # the Home idea, word for word


def build_quiz(client, token, user_id, project_id, workspace: Path, model: str) -> int:
    client.post("/api/providers/", json={"provider_type": "OLLAMA", "display_name": "Ollama"}).raise_for_status()
    print("models offered:", [m.get("litellm_id") for m in client.get("/api/providers/available-models").json()["models"]])
    conversation = client.post("/api/conversations/", json={
        "project_id": project_id, "title": "quiz", "agent_type": "engineer",
        "execution_mode": "AGENT"}).raise_for_status().json()
    asked, started = [], time.time()

    def approve(proposal):
        asked.append(proposal)
        print(f"[{time.time() - started:.0f}s] asked:", proposal.get("kind"),
              proposal.get("path") or proposal.get("command") or proposal.get("purpose"), flush=True)
        return True

    events = asyncio.run(drive(client, token, user_id, conversation["id"], QUIZ, approve=approve,
                               quiet_limit=1800, agent_mode="review", model_override=model))
    for event in events:
        if event.get("type") != "agent_delta":
            print(json.dumps(event)[:600])
    final, page = events[-1], workspace / "index.html"
    print(f"took {time.time() - started:.0f}s, status {final.get('status')}, asked {len(asked)} times")
    ok = final.get("status") == "COMPLETED" and page.exists()
    print("PASS" if ok else "FAIL", "the model built index.html", page.stat().st_size if page.exists() else "(missing)")
    return 0 if ok else 1


def main() -> int:
    temp = Path(tempfile.mkdtemp(prefix="forge-e2e-"))
    workspace, home = temp / "workspace", temp / "home"
    workspace.mkdir()
    plain = temp / "plain"  # a folder that never had Git, like a beginner's
    plain.mkdir()
    (plain / "notes.txt").write_text("mine\n", encoding="utf-8")
    home.mkdir()
    for args in (["init", "-q"], ["config", "user.email", "e2e@forge.local"], ["config", "user.name", "E2E"]):
        subprocess.run(["git", *args], cwd=workspace, check=True)
    (workspace / "README.md").write_text("# e2e\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=workspace, check=True)
    subprocess.run(["git", "commit", "-qm", "start"], cwd=workspace, check=True)

    env = {**os.environ, "ENVIRONMENT": "development", "DEBUG": "false",
           "DATABASE_URL": f"sqlite+aiosqlite:///{(temp / 'e2e.db').as_posix()}",
           "SECRET_KEY": secrets.token_hex(32), "ALLOW_PRIVATE_PROVIDER_NETWORKS": "true",
           "CORS_ORIGINS": f"http://127.0.0.1:{WEB_PORT}", "PYTHONUNBUFFERED": "1"}
    processes = []

    def start(name, args, cwd, environment=env):
        log = open(temp / f"{name}.log", "w", encoding="utf-8")
        processes.append(subprocess.Popen(args, cwd=cwd, env=environment, stdout=log, stderr=subprocess.STDOUT))

    subprocess.run([venv_python("apps/api"), "-m", "alembic", "upgrade", "head"], cwd=ROOT / "apps/api",
                   env=env, check=True, capture_output=True)

    try:
        start("model", [venv_python("apps/api"), str(ROOT / "scripts/e2e/mock_model.py"), str(MODEL_PORT)], temp)
        start("api", [venv_python("apps/api"), "-m", "uvicorn", "app.main:app", "--port", str(API_PORT)],
              ROOT / "apps/api")
        client = httpx.Client(base_url=BASE, timeout=30)
        wait_for(lambda: client.get("/api/health").status_code == 200, "the API")

        # A throwaway account in the temporary database; the password never leaves this process.
        account = {"email": "e2e@forge.local", "username": "e2e", "password": secrets.token_urlsafe(18) + "aA1!"}
        client.post("/api/auth/register", json=account).raise_for_status()
        token = client.post("/api/auth/login", json=account).raise_for_status().json()["access_token"]
        client.headers["Authorization"] = f"Bearer {token}"
        user_id = client.get("/api/auth/me").json()["id"]

        device = client.post("/api/devices/register", json={"name": "e2e", "device_type": "WINDOWS"}).json()
        config = temp / "agent.toml"
        config.write_text(
            f'[server]\nurl = "ws://127.0.0.1:{API_PORT}/ws/agent"\n[agent]\ndevice_id = "{device["id"]}"\n'
            f'[workspaces]\napproved = [{json.dumps(str(workspace))}, {json.dumps(str(plain))}]\n', encoding="utf-8")
        # Its own home folder, so pairing cannot overwrite your agent's saved credentials.
        agent_env = {**env, "HOME": str(home), "USERPROFILE": str(home)}
        start("agent", [venv_python("services/local-agent"), "run.py", "--config", str(config),
                        "--pair", device["pairing_code"], "--device-id", device["id"],
                        "--api", f"{BASE}/api", "--server", f"ws://127.0.0.1:{API_PORT}/ws/agent"],
              ROOT / "services/local-agent", agent_env)
        wait_for(lambda: client.get(f"/api/devices/{device['id']}").json().get("is_connected"), "the agent")

        ws_record = client.post("/api/workspaces/", json={
            "device_id": device["id"], "name": "e2e", "root_path": str(workspace)}).raise_for_status().json()
        project = client.post("/api/projects/", json={
            "workspace_id": ws_record["id"], "name": "e2e", "root_path": str(workspace)}).raise_for_status().json()
        if "--real" in sys.argv:
            return build_quiz(client, token, user_id, project["id"], workspace, sys.argv[sys.argv.index("--real") + 1])
        client.post("/api/providers/", json={
            "provider_type": "CUSTOM", "display_name": "Mock", "api_key": "mock-key",
            "base_url": f"http://127.0.0.1:{MODEL_PORT}/v1"}).raise_for_status()
        conversation = client.post("/api/conversations/", json={
            "project_id": project["id"], "title": "e2e", "agent_type": "engineer",
            "execution_mode": "AGENT"}).raise_for_status().json()

        if "--ui" in sys.argv:  # drive the real web app in a browser, then stop
            web_env = {**os.environ, "E2E_PORT": str(WEB_PORT), "LIVE_EMAIL": account["email"],
                       "LIVE_PASSWORD": account["password"], "NEXT_PUBLIC_API_URL": f"{BASE}/api",
                       "NEXT_PUBLIC_WS_URL": f"ws://127.0.0.1:{API_PORT}/ws/user"}
            return subprocess.run([shutil.which("npx") or "npx", "playwright", "test", "e2e/live.spec.ts"],
                                  cwd=ROOT / "apps/web", env=web_env).returncode

        asked = []
        events = asyncio.run(drive(client, token, user_id, conversation["id"],
                                   "Create hello.py that prints 1 to 10, then run it.",
                                   approve=lambda p: asked.append(p["kind"]) or True))
        final = events[-1]
        hello = workspace / "hello.py"
        usage = client.get("/api/usage").json()
        switches = [e for e in events if e.get("event_type") == "model_call" and e.get("switched_from")]
        checks = {
            "run completed": final.get("status") == "COMPLETED",
            "file written": hello.exists() and "range(1, 11)" in hello.read_text(encoding="utf-8"),
            "edit and command both asked for approval": "edit" in asked and "command" in asked,
            "command ran with exit 0": any(c.get("exit_code") == 0 for c in final.get("executed_commands", [])),
            "checkpoint made before writing": bool(final.get("checkpoint_id")),
            "switched away from the rate-limited model": bool(switches),
            "usage recorded": usage["total"]["calls"] > 0 and usage["total"]["prompt_tokens"] > 0,
        }
        checks["auditor reviewed and passed"] = (final.get("audit") or {}).get("verdict") == "pass"

        second = client.post("/api/conversations/", json={
            "project_id": project["id"], "title": "audit", "agent_type": "engineer",
            "execution_mode": "AGENT"}).raise_for_status().json()
        hello.unlink(missing_ok=True)
        events = asyncio.run(drive(client, token, user_id, second["id"],
                                   "Create hello.py that prints 1 to 10, then run it. [audit:reject]"))
        audits = [e for e in events if e.get("event_type") == "audit_result"]
        final = events[-1]
        checks["auditor sent the builder back once, then passed"] = (
            [a["verdict"] for a in audits if a["verdict"] != "reviewing"] == ["changes_needed", "pass"]
            and hello.read_text(encoding="utf-8").startswith("# reviewed"))

        third = client.post("/api/conversations/", json={
            "project_id": project["id"], "title": "no audit", "agent_type": "engineer",
            "execution_mode": "AGENT"}).raise_for_status().json()
        hello.unlink(missing_ok=True)
        events = asyncio.run(drive(client, token, user_id, third["id"],
                                   "Create hello.py that prints 1 to 10, then run it.", audit=False))
        checks["audit can be switched off"] = not any(e.get("event_type") == "audit_result" for e in events)

        fourth = client.post("/api/conversations/", json={
            "project_id": project["id"], "title": "plan", "agent_type": "engineer",
            "execution_mode": "AGENT"}).raise_for_status().json()
        hello.unlink(missing_ok=True)
        asked.clear()
        asyncio.run(drive(client, token, user_id, fourth["id"], "Create hello.py that prints 1 to 10.",
                          approve=lambda p: asked.append(p["kind"]) or True, agent_mode="plan_only"))
        checks["plan only wrote nothing, though the model tried"] = not hello.exists() and not asked
        events = asyncio.run(drive(client, token, user_id, fourth["id"], "Implement the plan above.",
                                   approve=lambda p: asked.append(p["kind"]) or True, agent_mode="review"))
        checks["building the plan then asks before writing"] = hello.exists() and "edit" in asked

        def git_conversation(title):
            return client.post("/api/conversations/", json={
                "project_id": project["id"], "title": title, "agent_type": "engineer",
                "execution_mode": "AGENT"}).raise_for_status().json()["id"]

        hello.unlink(missing_ok=True)
        events = asyncio.run(drive(client, token, user_id, git_conversation("reject"),
                                   "Create hello.py that prints 1 to 10.",
                                   approve=lambda p: False, agent_mode="review"))
        checks["a rejected change is never written"] = not hello.exists() and events[-1]["event_type"] == "completion"

        answers = iter(["call it greet.py"])
        asyncio.run(drive(client, token, user_id, git_conversation("redirect"),
                          "Create hello.py that prints 1 to 10.",
                          approve=lambda p: next(answers, True), agent_mode="autonomous"))
        checks["a rejection note changes what the agent does"] = (
            (workspace / "greet.py").exists() and not hello.exists())
        (workspace / "greet.py").unlink(missing_ok=True)

        stopped = git_conversation("stop")
        mid_run = []

        def revert_then_stop(_):
            mid_run.append(client.post(f"/api/workspaces/{ws_record['id']}/git/rollback",
                                       json={"ref": "any", "approved": True}, timeout=60).status_code)

        events = asyncio.run(drive(client, token, user_id, stopped, "Create hello.py that prints 1 to 10.",
                                   approve=revert_then_stop, agent_mode="review"))
        checks["a revert is refused while a task is running"] = mid_run[:1] == [409]
        checks["stop ends a run that is waiting for approval"] = (
            events[-1].get("status") == "CANCELLED" and not hello.exists())

        # Undo: the user's own uncommitted work must survive.
        (workspace / "README.md").write_text("# e2e\nmy unsaved notes\n", encoding="utf-8")
        (workspace / "mine.txt").write_text("untracked\n", encoding="utf-8")
        events = asyncio.run(drive(client, token, user_id, git_conversation("undo"),
                                   "Create hello.py that prints 1 to 10."))
        (workspace / "later.txt").write_text("made after the run\n", encoding="utf-8")
        rollback = lambda ref: client.post(f"/api/workspaces/{ws_record['id']}/git/rollback",
                                           json={"ref": ref, "approved": True}, timeout=200).raise_for_status().json()
        undone = rollback(events[-1]["checkpoint_id"])
        checks["undo removes the run's file, keeps your uncommitted work"] = (
            not hello.exists() and "my unsaved notes" in (workspace / "README.md").read_text(encoding="utf-8")
            and (workspace / "mine.txt").exists())
        rollback(undone.get("undo_checkpoint_id") or (undone.get("result") or {}).get("undo_checkpoint_id"))
        checks["the undo itself can be undone"] = hello.exists() and (workspace / "later.txt").exists()

        # A newcomer: chat before any project exists, then folders that have no Git history yet.
        chat = client.post("/api/conversations/", json={
            "title": "chat", "agent_type": "engineer", "execution_mode": "CHAT"}).raise_for_status().json()
        events = asyncio.run(drive(client, token, user_id, chat["id"], "What is an API?"))
        checks["chat works without a project"] = events[-1].get("status") == "COMPLETED"

        def build_in(folder):
            record = client.post("/api/workspaces/", json={
                "device_id": device["id"], "name": folder.name, "root_path": str(folder)}).raise_for_status().json()
            owner = client.post("/api/projects/", json={
                "workspace_id": record["id"], "name": folder.name,
                "root_path": str(folder)}).raise_for_status().json()
            talk = client.post("/api/conversations/", json={
                "project_id": owner["id"], "title": folder.name, "agent_type": "engineer",
                "execution_mode": "AGENT"}).raise_for_status().json()
            seen = []
            run = asyncio.run(drive(client, token, user_id, talk["id"], "Create hello.py that prints 1 to 10.",
                                    approve=lambda p: seen.append(p) or True, agent_mode="review"))
            return record, seen, run[-1]

        record, seen, final = build_in(plain)
        checks["a folder without Git asks to start history, then builds"] = (
            [p.get("purpose") for p in seen].count("git_init") == 1
            and (plain / ".git").exists() and (plain / "hello.py").exists())
        checks["review mode does not ask before reading"] = not any(
            p.get("kind") not in ("edit", "command") for p in seen)
        client.post(f"/api/workspaces/{record['id']}/git/rollback",
                    json={"ref": final["checkpoint_id"], "approved": True}, timeout=200).raise_for_status()
        checks["undo works in that folder and keeps your files"] = (
            not (plain / "hello.py").exists() and (plain / "notes.txt").read_text(encoding="utf-8") == "mine\n")

        created = client.post(f"/api/devices/{device['id']}/folders", json={
            "parent_path": str(plain), "folder_name": "fresh", "confirmed": True},
            timeout=60).raise_for_status().json()
        _, seen, _ = build_in(plain / "fresh")
        checks["a folder Forge creates is ready to build in"] = (
            created.get("git_ready") is True and (plain / "fresh/hello.py").exists()
            and not any(p.get("purpose") == "git_init" for p in seen))

        for name, ok in checks.items():
            print(("PASS " if ok else "FAIL ") + name)
        if not all(checks.values()):
            print(json.dumps({k: final.get(k) for k in ("status", "error", "content", "executed_commands")},
                             indent=1)[:3000])
            return 1
        return 0
    finally:
        for process in reversed(processes):
            process.terminate()
        for process in processes:
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
        if "--keep" in sys.argv:
            print(f"Logs and workspace kept in {temp}")
        else:
            shutil.rmtree(temp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
