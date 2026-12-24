"""
Tool base class + registry (the "plugin system", requirement #15).

Every capability in JARVIS is implemented as a Tool subclass with:
  - a unique `name`
  - a `description` (used both for humans and for LLM function-calling)
  - a JSON-schema `parameters` dict
  - a `dangerous` flag: destructive/irreversible/financial/communication
    actions must set this True so the permission gate (agent/permissions.py)
    requires explicit confirmation before they run.
  - a `run(**kwargs) -> ToolResult` method with the REAL implementation.

The registry lets the agent brain discover tools dynamically and lets the
API expose them, without either one hardcoding a tool list.
"""
from __future__ import annotations

import time
import traceback
from dataclasses import dataclass, field
from typing import Any, Callable, Optional


@dataclass
class ToolResult:
    ok: bool
    output: Any = None
    error: Optional[str] = None
    duration_s: float = 0.0

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "output": self.output,
            "error": self.error,
            "duration_s": round(self.duration_s, 4),
        }


class Tool:
    name: str = "unnamed_tool"
    description: str = ""
    parameters: dict = field(default_factory=dict)
    dangerous: bool = False
    requires: list[str] = []  # optional python packages this tool needs

    def available(self) -> tuple[bool, Optional[str]]:
        """Check whether this tool's dependencies are importable.
        Returns (True, None) if OK, else (False, reason)."""
        for mod in self.requires:
            try:
                __import__(mod)
            except ImportError as exc:
                return False, f"missing dependency '{mod}' ({exc})"
        return True, None

    def run(self, **kwargs) -> ToolResult:  # pragma: no cover - overridden
        raise NotImplementedError

    def execute(self, **kwargs) -> ToolResult:
        """Wraps run() with timing + error capture so a single bad tool
        can never crash the whole agent loop (requirement: error recovery)."""
        ok, reason = self.available()
        if not ok:
            return ToolResult(ok=False, error=f"Tool '{self.name}' unavailable: {reason}")
        start = time.time()
        try:
            result = self.run(**kwargs)
            if not isinstance(result, ToolResult):
                result = ToolResult(ok=True, output=result)
        except Exception as exc:  # noqa: BLE001 - intentional: never crash the loop
            result = ToolResult(
                ok=False,
                error=f"{type(exc).__name__}: {exc}",
                output={"traceback": traceback.format_exc()},
            )
        result.duration_s = time.time() - start
        return result

    def schema(self) -> dict:
        """Function-calling schema consumable by Gemini / OpenAI / Claude."""
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters or {"type": "object", "properties": {}},
        }


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Optional[Tool]:
        return self._tools.get(name)

    def all(self) -> list[Tool]:
        return list(self._tools.values())

    def schemas(self) -> list[dict]:
        return [t.schema() for t in self._tools.values()]

    def status(self) -> list[dict]:
        """Health check for every registered tool (requirement #16: tool
        health monitoring)."""
        out = []
        for t in self._tools.values():
            ok, reason = t.available()
            out.append({"name": t.name, "available": ok, "reason": reason, "dangerous": t.dangerous})
        return out
