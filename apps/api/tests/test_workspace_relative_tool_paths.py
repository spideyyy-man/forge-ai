import ntpath
import os
import posixpath

from app.agents.workflow import resolve_workspace_tool_arguments


def test_workspace_relative_file_tools_are_anchored_to_selected_root():
    root = r"C:\Users\qa\todo-project"

    cases = [
        ("read_file", {"path": "db/schema.sql"}, "path"),
        ("list_directory", {"path": "src"}, "path"),
        ("search_text", {"root_path": "src"}, "root_path"),
        ("git_status", {"repo_path": "."}, "repo_path"),
        ("git_diff", {"repo_path": "."}, "repo_path"),
        ("git_commit", {"repo_path": "."}, "repo_path"),
        ("apply_edit", {"path": "src/app.js"}, "path"),
        ("execute_command", {"command": "pytest", "cwd": "tests"}, "cwd"),
    ]

    for tool_name, arguments, key in cases:
        result = resolve_workspace_tool_arguments(tool_name, arguments, root)
        assert result[key] == ntpath.join(root, arguments[key])
        assert arguments[key] in ("db/schema.sql", "src", ".", "src/app.js", "tests")


def test_absolute_paths_are_preserved_for_local_agent_boundary_checks():
    root = r"C:\Users\qa\todo-project"
    absolute = r"C:\Users\qa\todo-project\db\schema.sql"

    result = resolve_workspace_tool_arguments("read_file", {"path": absolute}, root)

    assert result["path"] == absolute


def test_unknown_tool_arguments_are_left_untouched():
    arguments = {"query": "needle"}

    assert resolve_workspace_tool_arguments("unknown", arguments, r"C:\repo") == arguments


def test_windows_device_paths_resolve_correctly_on_a_posix_server(monkeypatch):
    monkeypatch.setattr(os, "path", posixpath)
    root = r"C:\Users\qa\todo-project"

    absolute = resolve_workspace_tool_arguments("read_file", {"path": root + r"\a.py"}, root)
    relative = resolve_workspace_tool_arguments("read_file", {"path": "a.py"}, root)

    assert absolute["path"] == relative["path"] == root + r"\a.py"
