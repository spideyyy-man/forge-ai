"""Unit tests for the bounded tool-calling engineering loop.

The loop's collaborators (model, remote tool exec, approval, emit) are injected, so
these tests drive it with fakes and assert the approval gate, undo buffer, rejection
path, and step bound — no network or local agent required.
"""
import json
import pytest

from app.agents.engineering_loop import run_engineering_loop, message_to_dict


class FakeMessage:
    """Mimics a LiteLLM response message object."""
    def __init__(self, content=None, tool_calls=None):
        self.content = content
        self.tool_calls = tool_calls


class FakeToolCall:
    def __init__(self, call_id, name, arguments):
        self.id = call_id
        self.type = "function"
        self.function = type("F", (), {"name": name, "arguments": arguments})()


def _tool_call(call_id, name, **args):
    return FakeToolCall(call_id, name, json.dumps(args))


async def _noop_emit(event):
    pass


async def _always_fail_tool(name, args):
    raise AssertionError(f"exec_tool should not be called for {name} in this test")


async def test_plain_text_answer_ends_loop():
    """A completion with no tool calls returns immediately as the final text."""
    async def complete(messages, tools):
        return {"success": True, "message": FakeMessage(content="Here is my analysis.")}

    result = await run_engineering_loop(
        description="Explain the repo", repo_context="", workspace_path="/ws",
        complete=complete, exec_tool=_always_fail_tool,
        request_approval=lambda p: pytest.fail("no approval expected"),
        emit=_noop_emit, device_connected=True,
    )
    assert result["text"] == "Here is my analysis."
    assert result["modified_files"] == []
    assert result["steps"] == 1


async def test_read_tool_runs_without_approval_then_summary():
    """Read tools execute immediately; a following text turn ends the loop."""
    turns = [
        FakeMessage(tool_calls=[_tool_call("c1", "read_file", path="/ws/app.py")]),
        FakeMessage(content="I read app.py; nothing to change."),
    ]
    calls = []

    async def complete(messages, tools):
        return {"success": True, "message": turns[len(calls)]}

    async def exec_tool(name, args):
        calls.append((name, args))
        return {"success": True, "content": "print('hi')\n"}

    approvals = []
    result = await run_engineering_loop(
        description="look", repo_context="", workspace_path="/ws",
        complete=complete, exec_tool=exec_tool,
        request_approval=lambda p: approvals.append(p) or True,
        emit=_noop_emit, device_connected=True,
    )
    assert calls == [("read_file", {"path": "/ws/app.py"})]
    assert approvals == []  # read tools are never gated
    assert "app.py" in result["text"]


async def test_apply_edit_requires_approval_and_records_undo():
    """apply_edit: dry-run preview -> approval -> real write -> undo buffer captured."""
    turns = [
        FakeMessage(tool_calls=[_tool_call("c1", "apply_edit", path="/ws/a.py", content="new\n")]),
        FakeMessage(content="Edited a.py."),
    ]
    completions = {"n": 0}
    exec_log = []
    proposals = []

    async def complete(messages, tools):
        m = turns[completions["n"]]
        completions["n"] += 1
        return {"success": True, "message": m}

    async def exec_tool(name, args):
        exec_log.append((name, dict(args)))
        if name == "apply_edit" and args.get("dry_run"):
            return {"success": True, "diff": "--- a/a.py\n+++ b/a.py\n+new", "additions": 1,
                    "deletions": 0, "created": False, "unchanged": False}
        if name == "apply_edit":
            return {"success": True, "old_content": "old\n", "created": False, "size": 4}
        return {"success": True}

    async def request_approval(proposal):
        proposals.append(proposal)
        return True

    result = await run_engineering_loop(
        description="edit a.py", repo_context="", workspace_path="/ws",
        complete=complete, exec_tool=exec_tool, request_approval=request_approval,
        emit=_noop_emit, device_connected=True,
    )

    # Dry-run happened before the real write.
    assert exec_log[0] == ("apply_edit", {"path": "/ws/a.py", "content": "new\n", "dry_run": True})
    assert exec_log[1] == ("apply_edit", {"path": "/ws/a.py", "content": "new\n", "dry_run": False})
    assert len(proposals) == 1 and proposals[0]["kind"] == "edit" and proposals[0]["additions"] == 1
    assert result["modified_files"] == ["/ws/a.py"]
    assert result["undo"] == [{"path": "/ws/a.py", "old_content": "old\n", "was_created": False}]


async def test_replace_in_file_uses_same_approval_and_undo_gate():
    turns = [
        FakeMessage(tool_calls=[_tool_call(
            "c1", "replace_in_file", path="/ws/a.py",
            old_text="value = 1", new_text="value = 2",
        )]),
        FakeMessage(content="Updated the value."),
    ]
    n = {"value": 0}
    calls = []
    proposals = []

    async def complete(messages, tools):
        msg = turns[n["value"]]
        n["value"] += 1
        return {"success": True, "message": msg}

    async def exec_tool(name, args):
        calls.append((name, dict(args)))
        if args.get("dry_run"):
            return {"success": True, "diff": "-value = 1\n+value = 2\n", "additions": 1,
                    "deletions": 1, "created": False, "unchanged": False}
        return {"success": True, "old_content": "value = 1\n", "created": False}

    async def approve(proposal):
        proposals.append(proposal)
        return True

    result = await run_engineering_loop(
        description="Change value", repo_context="", workspace_path="/ws",
        complete=complete, exec_tool=exec_tool, request_approval=approve,
        emit=_noop_emit, device_connected=True,
    )
    assert [call[0] for call in calls] == ["replace_in_file", "replace_in_file"]
    assert [call[1]["dry_run"] for call in calls] == [True, False]
    assert len(proposals) == 1 and proposals[0]["kind"] == "edit"
    assert result["modified_files"] == ["/ws/a.py"]
    assert result["undo"][0]["old_content"] == "value = 1\n"


async def test_apply_edit_rejected_is_not_written():
    """If the user rejects, no real write happens and nothing is recorded as modified."""
    turns = [
        FakeMessage(tool_calls=[_tool_call("c1", "apply_edit", path="/ws/a.py", content="new\n")]),
        FakeMessage(content="Understood, I won't change it."),
    ]
    completions = {"n": 0}
    real_writes = []

    async def complete(messages, tools):
        m = turns[completions["n"]]
        completions["n"] += 1
        return {"success": True, "message": m}

    async def exec_tool(name, args):
        if name == "apply_edit" and args.get("dry_run"):
            return {"success": True, "diff": "+new", "additions": 1, "deletions": 0,
                    "created": False, "unchanged": False}
        if name == "apply_edit":
            real_writes.append(args)
            return {"success": True, "old_content": "old\n"}
        return {"success": True}

    async def reject(proposal):
        return False

    result = await run_engineering_loop(
        description="edit", repo_context="", workspace_path="/ws",
        complete=complete, exec_tool=exec_tool, request_approval=reject,
        emit=_noop_emit, device_connected=True,
    )
    assert real_writes == []            # never wrote
    assert result["modified_files"] == []
    assert result["undo"] == []


async def test_no_device_keeps_local_jarvis_memory_tools_but_no_workspace_tools():
    """Without a connected agent the loop may use JARVIS memory, but cannot edit the workspace."""
    seen_tools = {}

    async def complete(messages, tools):
        seen_tools["tools"] = tools
        return {"success": True, "message": FakeMessage(content="Connect the agent to edit.")}

    result = await run_engineering_loop(
        description="edit", repo_context="", workspace_path="/ws",
        complete=complete, exec_tool=_always_fail_tool,
        request_approval=lambda p: pytest.fail("no approval"),
        emit=_noop_emit, device_connected=False,
    )
    assert {tool["function"]["name"] for tool in seen_tools["tools"]} == {"jarvis_get_context", "jarvis_propose_memory"}
    assert result["modified_files"] == []


async def test_repeated_read_loop_stops_early_and_requests_final_summary():
    """A model that repeats one read gets a no-tools summary turn instead of burning max_steps."""
    seen_tools = []

    async def complete(messages, tools):
        seen_tools.append(tools)
        return {"success": True, "message": FakeMessage(
            tool_calls=[_tool_call("c", "read_file", path="/ws/x")])}

    async def exec_tool(name, args):
        return {"success": True, "content": "..."}

    result = await run_engineering_loop(
        description="loop", repo_context="", workspace_path="/ws",
        complete=complete, exec_tool=exec_tool,
        request_approval=lambda p: True, emit=_noop_emit,
        device_connected=True, max_steps=3,
    )
    assert result["steps"] == 2
    assert seen_tools[-1] is None
    assert "stopped a repeated read request" in result["text"].lower()


def test_message_to_dict_normalizes_tool_calls():
    msg = FakeMessage(content="", tool_calls=[_tool_call("id1", "read_file", path="/a")])
    d = message_to_dict(msg)
    assert d["role"] == "assistant"
    assert d["tool_calls"][0]["id"] == "id1"
    assert d["tool_calls"][0]["function"]["name"] == "read_file"
    assert json.loads(d["tool_calls"][0]["function"]["arguments"]) == {"path": "/a"}


async def test_repeated_read_call_is_deduplicated_and_finalized_without_tools():
    """Repeated identical reads are not re-executed; the model gets one summary turn."""
    completion_count = 0
    executed = []

    async def complete(messages, tools):
        nonlocal completion_count
        completion_count += 1
        if completion_count <= 2:
            assert tools is not None
            return {"success": True, "message": FakeMessage(
                tool_calls=[_tool_call(f"c{completion_count}", "list_directory", path="/ws")]
            )}
        assert tools is None
        return {"success": True, "message": FakeMessage(content="The project contains app.py.")}

    async def exec_tool(name, args):
        executed.append((name, args))
        return {"success": True, "entries": [{"name": "app.py", "type": "file"}]}

    result = await run_engineering_loop(
        description="List the project once and summarize.",
        repo_context="",
        workspace_path="/ws",
        complete=complete,
        exec_tool=exec_tool,
        request_approval=lambda proposal: pytest.fail("read tools need no approval"),
        emit=_noop_emit,
        device_connected=True,
    )

    assert executed == [("list_directory", {"path": "/ws"})]
    assert completion_count == 3
    assert result["text"] == "The project contains app.py."
    assert result["steps"] == 2
