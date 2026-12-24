"""
Persistent memory for JARVIS, backed by SQLite (stdlib only — no extra
dependency, works identically on Windows/macOS/Linux).

Memories are namespaced by "kind" (preference, instruction, project,
frequent_app, past_task, language, workflow, fact) and are fully
inspectable, correctable and deletable by the user, as required by the
spec ("the user must be able to inspect, correct, and delete stored
memories").
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS memories (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    key TEXT,
    value TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_memories_kind ON memories(kind);
CREATE INDEX IF NOT EXISTS idx_memories_key ON memories(key);
"""


@dataclass
class Memory:
    id: str
    kind: str
    key: Optional[str]
    value: Any
    created_at: float
    updated_at: float

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "key": self.key,
            "value": self.value,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class MemoryStore:
    """Thread-safe-enough (one connection per call) SQLite memory store."""

    def __init__(self, db_path: Path | str):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def remember(self, kind: str, value: Any, key: Optional[str] = None) -> Memory:
        """Store a new memory, or update it if `key` already exists within `kind`."""
        now = time.time()
        payload = json.dumps(value) if not isinstance(value, str) else value
        with self._conn() as conn:
            if key is not None:
                row = conn.execute(
                    "SELECT id, created_at FROM memories WHERE kind=? AND key=?",
                    (kind, key),
                ).fetchone()
                if row:
                    mem_id, created_at = row
                    conn.execute(
                        "UPDATE memories SET value=?, updated_at=? WHERE id=?",
                        (payload, now, mem_id),
                    )
                    return Memory(mem_id, kind, key, value, created_at, now)
            mem_id = str(uuid.uuid4())
            conn.execute(
                "INSERT INTO memories (id, kind, key, value, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                (mem_id, kind, key, payload, now, now),
            )
            return Memory(mem_id, kind, key, value, now, now)

    def recall(self, kind: Optional[str] = None, key: Optional[str] = None) -> list[Memory]:
        query = "SELECT id, kind, key, value, created_at, updated_at FROM memories WHERE 1=1"
        params: list[Any] = []
        if kind is not None:
            query += " AND kind=?"
            params.append(kind)
        if key is not None:
            query += " AND key=?"
            params.append(key)
        query += " ORDER BY updated_at DESC"
        with self._conn() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row_to_memory(r) for r in rows]

    def get(self, memory_id: str) -> Optional[Memory]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT id, kind, key, value, created_at, updated_at FROM memories WHERE id=?",
                (memory_id,),
            ).fetchone()
        return self._row_to_memory(row) if row else None

    def correct(self, memory_id: str, new_value: Any) -> bool:
        payload = json.dumps(new_value) if not isinstance(new_value, str) else new_value
        with self._conn() as conn:
            cur = conn.execute(
                "UPDATE memories SET value=?, updated_at=? WHERE id=?",
                (payload, time.time(), memory_id),
            )
        return cur.rowcount > 0

    def forget(self, memory_id: str) -> bool:
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM memories WHERE id=?", (memory_id,))
        return cur.rowcount > 0

    def forget_all(self, kind: Optional[str] = None) -> int:
        with self._conn() as conn:
            if kind:
                cur = conn.execute("DELETE FROM memories WHERE kind=?", (kind,))
            else:
                cur = conn.execute("DELETE FROM memories")
        return cur.rowcount

    @staticmethod
    def _row_to_memory(row) -> Memory:
        mem_id, kind, key, value, created_at, updated_at = row
        try:
            value = json.loads(value)
        except (json.JSONDecodeError, TypeError):
            pass
        return Memory(mem_id, kind, key, value, created_at, updated_at)
