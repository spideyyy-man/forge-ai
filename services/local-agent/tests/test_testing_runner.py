"""Tests for safe test-command discovery and explicit execution."""
from app.testing.runner import TestRunner


class FakeExecutor:
    def __init__(self):
        self.commands = []

    async def execute(self, command, **kwargs):
        self.commands.append((command, kwargs))
        return {"success": True, "exit_code": 0}


async def test_run_tests_dry_run_discovers_without_executing(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[tool.pytest.ini_options]\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_app.py").write_text("def test_ok(): pass")
    executor = FakeExecutor()
    runner = TestRunner(executor)
    result = await runner.run_tests(str(tmp_path), dry_run=True)
    assert result["success"] is True
    assert result["test_command"] == "pytest"
    assert result["dry_run"] is True
    assert executor.commands == []


async def test_run_tests_executes_explicitly_supplied_command(tmp_path):
    executor = FakeExecutor()
    runner = TestRunner(executor)
    result = await runner.run_tests(str(tmp_path), test_command="pytest tests/")
    assert result["success"] is True
    assert executor.commands[0][0] == "pytest tests/"
