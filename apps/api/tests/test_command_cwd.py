"""A command with no cwd must run in the project, not in the agent's own folder."""
from app.agents.workflow import resolve_workspace_tool_arguments


def test_command_without_cwd_runs_in_the_workspace():
    workspace = "C:\\work\\app"
    assert resolve_workspace_tool_arguments("execute_command", {"command": "x"}, workspace)["cwd"] == workspace
    given = resolve_workspace_tool_arguments("execute_command", {"command": "x", "cwd": "sub"}, workspace)
    assert given["cwd"] == "C:\\work\\app\\sub"
    assert "cwd" not in resolve_workspace_tool_arguments("read_file", {"path": "a"}, workspace)
