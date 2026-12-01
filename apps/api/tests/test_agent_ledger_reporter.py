from types import SimpleNamespace

from app.api import conversations


def test_forge_lifecycle_uses_shared_reporter_without_prompt_content(monkeypatch):
    monkeypatch.setattr(conversations.os, "name", "nt")
    monkeypatch.setattr(conversations.os.path, "isfile", lambda _path: True)
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        action = args[args.index("-Action") + 1]
        if action == "start":
            return SimpleNamespace(returncode=0, stdout="task_id=ledger-123 event=start\n")
        return SimpleNamespace(returncode=0, stdout=f"event={action}\n")

    monkeypatch.setattr(conversations.subprocess, "run", fake_run)

    task_id = conversations._report_agent_lifecycle("start", "Forge AI", detail="Forge AI run started")
    assert task_id == "ledger-123"

    conversations._report_agent_lifecycle("done", "Forge AI", task_id, "Run completed; verification=passed")
    start_args, start_kwargs = calls[0]
    done_args, done_kwargs = calls[1]

    assert start_args[start_args.index("-Agent") + 1] == "Forge AI"
    assert start_args[start_args.index("-Task") + 1] == "Forge AI engineering run"
    assert "private prompt" not in " ".join(start_args)
    assert done_args[done_args.index("-TaskId") + 1] == "ledger-123"
    assert done_args[done_args.index("-Action") + 1] == "done"
    assert start_kwargs["timeout"] == 8
    assert done_kwargs["timeout"] == 8
