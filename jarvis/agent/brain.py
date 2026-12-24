"""
The JARVIS brain (requirement #1/#8): understand -> plan -> select tools ->
execute -> verify -> recover from errors -> report.

This is deliberately NOT an opaque "do everything in one call" function.
Each stage is a method you can unit test in isolation, and the result
object (`TurnResult`) carries the full trace, so the API/UI/voice layers
can show exactly what happened rather than just a final sentence.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from ..memory.store import MemoryStore
from ..tools.base import ToolRegistry, ToolResult
from .logging_utils import ExecutionLog
from .permissions import needs_confirmation, already_confirmed
from .planner import Plan, PlanStep, Planner

# Errors whose message suggests a transient/safe-to-retry failure
# (requirement #16: "automatic retries for safe transient failures").
_RETRYABLE_HINTS = ("timeout", "temporarily", "connection", "try again", "503", "429")


@dataclass
class StepOutcome:
    step: PlanStep
    result: Optional[ToolResult]
    skipped_reason: Optional[str] = None
    retried: bool = False

    def to_dict(self) -> dict:
        return {
            "tool": self.step.tool,
            "args": self.step.args,
            "why": self.step.why,
            "result": self.result.to_dict() if self.result else None,
            "skipped_reason": self.skipped_reason,
            "retried": self.retried,
        }


@dataclass
class TurnResult:
    command: str
    plan_summary: str
    outcomes: list[StepOutcome] = field(default_factory=list)
    clarification_needed: Optional[str] = None
    report: str = ""

    def to_dict(self) -> dict:
        return {
            "command": self.command,
            "plan_summary": self.plan_summary,
            "outcomes": [o.to_dict() for o in self.outcomes],
            "clarification_needed": self.clarification_needed,
            "report": self.report,
        }

    @property
    def all_ok(self) -> bool:
        return all(o.result.ok for o in self.outcomes if o.result is not None) and not any(
            o.skipped_reason for o in self.outcomes
        )


ConfirmFn = Callable[[str, PlanStep], bool]


class JarvisBrain:
    def __init__(
        self,
        registry: ToolRegistry,
        planner: Planner,
        memory: MemoryStore,
        execution_log: ExecutionLog,
        confirm_fn: Optional[ConfirmFn] = None,
    ):
        self.registry = registry
        self.planner = planner
        self.memory = memory
        self.log = execution_log
        # Default confirm_fn: deny by default (safe). The API/UI layer
        # should pass a real one wired to an actual user prompt.
        self.confirm_fn = confirm_fn or (lambda category, step: False)
        self.history: list[dict] = []

    def handle(self, command: str) -> TurnResult:
        self.log.record("command_received", command=command)
        self.history.append({"role": "user", "content": command})

        memories = [m.to_dict() for m in self.memory.recall(kind="preference")] + [
            m.to_dict() for m in self.memory.recall(kind="instruction")
        ]
        plan: Plan = self.planner.plan(command, history=self.history, memories=memories)

        if plan.clarification_needed and not plan.steps:
            result = TurnResult(command=command, plan_summary=plan.summary, clarification_needed=plan.clarification_needed)
            result.report = plan.clarification_needed
            self.history.append({"role": "assistant", "content": result.report})
            self.log.record("clarification_requested", question=plan.clarification_needed)
            return result

        result = TurnResult(command=command, plan_summary=plan.summary)
        last_output: Any = None
        for step in plan.steps:
            self._pipe_previous_output(step, last_output)
            outcome = self._execute_step(step)
            result.outcomes.append(outcome)
            if outcome.result and outcome.result.ok:
                last_output = outcome.result.output

        result.report = self._summarize(result)
        self.history.append({"role": "assistant", "content": result.report})
        self.memory.remember("past_task", {"command": command, "ok": result.all_ok}, key=None)
        self.log.record("turn_complete", command=command, ok=result.all_ok, report=result.report)
        return result

    # ------------------------------------------------------------------
    @staticmethod
    def _pipe_previous_output(step: PlanStep, last_output: Any) -> None:
        """Lets a later step consume an earlier step's verified output --
        e.g. the fallback planner's research-then-PDF workflow marks the
        report body with the placeholder '__FILL_FROM_SEARCH__'; this
        splices in the actual (verified) search results instead of asking
        the tool to hallucinate findings it never saw."""
        if last_output is None:
            return

        def rewrite(node: Any) -> Any:
            if isinstance(node, str) and node == "__FILL_FROM_SEARCH__":
                if isinstance(last_output, list):
                    lines = [f"- {r.get('title', r)} ({r.get('url', '')})" for r in last_output]
                    return "Top results:\n" + "\n".join(lines) if lines else "No results were found."
                return str(last_output)
            if isinstance(node, dict):
                return {k: rewrite(v) for k, v in node.items()}
            if isinstance(node, list):
                return [rewrite(v) for v in node]
            return node

        step.args = rewrite(step.args)

    def _execute_step(self, step: PlanStep) -> StepOutcome:
        tool = self.registry.get(step.tool)
        if tool is None:
            self.log.record("step_skipped", tool=step.tool, reason="unknown tool")
            return StepOutcome(step=step, result=None, skipped_reason=f"Unknown tool '{step.tool}'")

        category = needs_confirmation(step.tool, step.args, tool.dangerous)
        if category and not already_confirmed(step.args):
            allowed = self.confirm_fn(category, step)
            if not allowed:
                self.log.record("step_blocked", tool=step.tool, category=category)
                return StepOutcome(
                    step=step,
                    result=None,
                    skipped_reason=f"Blocked: needs user confirmation for '{category}'",
                )
            step.args["confirmed"] = True

        result = tool.execute(**step.args)
        retried = False
        if not result.ok and result.error and any(h in result.error.lower() for h in _RETRYABLE_HINTS):
            time.sleep(0.5)
            result = tool.execute(**step.args)
            retried = True

        self.log.record(
            "step_executed",
            tool=step.tool,
            args=step.args,
            ok=result.ok,
            error=result.error,
            retried=retried,
        )
        return StepOutcome(step=step, result=result, retried=retried)

    @staticmethod
    def _summarize(result: TurnResult) -> str:
        if not result.outcomes:
            return "No action was taken."
        lines = []
        for o in result.outcomes:
            if o.skipped_reason:
                lines.append(f"- Skipped {o.step.tool}: {o.skipped_reason}")
            elif o.result and o.result.ok:
                lines.append(f"- {o.step.why or o.step.tool}: done.")
            else:
                err = o.result.error if o.result else "unknown error"
                lines.append(f"- {o.step.why or o.step.tool}: FAILED ({err}).")
        return "\n".join(lines)
