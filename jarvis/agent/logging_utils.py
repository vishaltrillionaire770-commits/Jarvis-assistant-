"""
Execution history + error logs (requirement #16).

Append-only JSONL under <data_dir>/logs/execution.jsonl so a returning user
(or the API's /logs endpoint) can see exactly what JARVIS did, including
failures — "never claim an action succeeded unless its result has been
verified" is enforced by always logging the verified ToolResult, not the
agent's intention.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any


class ExecutionLog:
    def __init__(self, data_dir: Path):
        self.path = Path(data_dir) / "logs" / "execution.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def record(self, event_type: str, **fields: Any) -> dict:
        entry = {"ts": time.time(), "type": event_type, **fields}
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, default=str) + "\n")
        return entry

    def tail(self, n: int = 100) -> list[dict]:
        if not self.path.exists():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()[-n:]
        out = []
        for line in lines:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out
