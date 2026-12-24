from unittest.mock import patch

from jarvis.agent import ExecutionLog, JarvisBrain, Planner
from jarvis.memory import MemoryStore
from jarvis.tools import build_default_registry
from jarvis.tools.base import ToolResult


def make_brain(tmp_path, confirm_fn=None):
    registry = build_default_registry()
    memory = MemoryStore(tmp_path / "mem.db")
    log = ExecutionLog(tmp_path)
    planner = Planner(registry)
    brain = JarvisBrain(registry, planner, memory, log, confirm_fn=confirm_fn)
    return brain, registry, memory, log


def test_dangerous_action_blocked_by_default(tmp_path):
    brain, *_ = make_brain(tmp_path)  # default confirm_fn denies everything
    f = tmp_path / "important.txt"
    f.write_text("keep me")
    result = brain.handle(f"delete {f}")
    assert result.outcomes[0].skipped_reason is not None
    assert f.exists()  # never actually deleted


def test_dangerous_action_allowed_when_confirmed(tmp_path):
    brain, *_ = make_brain(tmp_path, confirm_fn=lambda cat, step: True)
    f = tmp_path / "important.txt"
    f.write_text("keep me")
    result = brain.handle(f"delete {f}")
    assert result.outcomes[0].result.ok
    assert not f.exists()


def test_unknown_tool_in_plan_is_reported_not_crashed(tmp_path):
    brain, registry, *_ = make_brain(tmp_path, confirm_fn=lambda c, s: True)
    from jarvis.agent.planner import Plan, PlanStep

    with patch.object(brain.planner, "plan", return_value=Plan(steps=[PlanStep("not_a_real_tool", {})])):
        result = brain.handle("do something nonexistent")
    assert result.outcomes[0].skipped_reason == "Unknown tool 'not_a_real_tool'"


def test_transient_error_is_retried_once(tmp_path):
    brain, registry, *_ = make_brain(tmp_path, confirm_fn=lambda c, s: True)
    tool = registry.get("system_monitor")
    calls = {"n": 0}

    def flaky(**kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return ToolResult(ok=False, error="Connection timeout, please try again")
        return ToolResult(ok=True, output={"percent": 1})

    with patch.object(tool, "run", side_effect=flaky):
        result = brain.handle("check my cpu")
    assert calls["n"] == 2
    assert result.outcomes[0].retried is True
    assert result.outcomes[0].result.ok


def test_execution_is_logged(tmp_path):
    brain, _, _, log = make_brain(tmp_path, confirm_fn=lambda c, s: True)
    brain.handle("check my ram")
    entries = log.tail(50)
    types = [e["type"] for e in entries]
    assert "command_received" in types
    assert "step_executed" in types
    assert "turn_complete" in types


def test_past_task_is_remembered(tmp_path):
    brain, _, memory, _ = make_brain(tmp_path, confirm_fn=lambda c, s: True)
    brain.handle("check my battery")
    tasks = memory.recall(kind="past_task")
    assert len(tasks) == 1
    assert tasks[0].value["command"] == "check my battery"


def test_unrecognized_command_returns_clarifying_question(tmp_path):
    brain, *_ = make_brain(tmp_path)
    result = brain.handle("do the thing with the stuff")
    assert result.clarification_needed is not None
    assert result.report == result.clarification_needed
