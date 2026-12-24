"""
File & folder management tool (requirement #5). Stdlib only, so it works
identically and is fully testable on every platform including this sandbox.
"""
from __future__ import annotations

import fnmatch
import os
import shutil
import zipfile
from pathlib import Path

from .base import Tool, ToolResult


def _safe_path(p: str) -> Path:
    return Path(p).expanduser().resolve()


class FileManagerTool(Tool):
    name = "file_manager"
    description = (
        "Create, rename, move, copy, delete, search, zip and unzip files/folders. "
        "action: one of create_folder, create_file, rename, move, copy, delete, "
        "search, zip, unzip, read_text, list_dir."
    )
    dangerous = False  # individual actions are flagged dangerous below
    parameters = {
        "type": "object",
        "properties": {
            "action": {"type": "string"},
            "path": {"type": "string"},
            "dest": {"type": "string"},
            "pattern": {"type": "string"},
            "content": {"type": "string"},
            "confirmed": {"type": "boolean"},
        },
        "required": ["action", "path"],
    }

    DESTRUCTIVE_ACTIONS = {"delete"}

    def run(
        self,
        action: str,
        path: str,
        dest: str | None = None,
        pattern: str | None = None,
        content: str = "",
        confirmed: bool = False,
    ) -> ToolResult:
        p = _safe_path(path)

        if action in self.DESTRUCTIVE_ACTIONS and not confirmed:
            return ToolResult(
                ok=False,
                error=(
                    f"'{action}' on {p} is destructive and requires confirmed=true. "
                    "Ask the user to confirm before retrying."
                ),
            )

        if action == "create_folder":
            p.mkdir(parents=True, exist_ok=True)
            return ToolResult(ok=True, output=f"Created folder {p}")

        if action == "create_file":
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
            return ToolResult(ok=True, output=f"Created file {p} ({len(content)} chars)")

        if action == "read_text":
            if not p.exists():
                return ToolResult(ok=False, error=f"{p} does not exist")
            return ToolResult(ok=True, output=p.read_text(encoding="utf-8", errors="replace"))

        if action == "list_dir":
            if not p.exists() or not p.is_dir():
                return ToolResult(ok=False, error=f"{p} is not a directory")
            entries = sorted(os.listdir(p))
            return ToolResult(ok=True, output=entries)

        if action == "rename" or action == "move":
            if dest is None:
                return ToolResult(ok=False, error="'dest' is required for rename/move")
            d = _safe_path(dest)
            if not p.exists():
                return ToolResult(ok=False, error=f"{p} does not exist")
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(d))
            return ToolResult(ok=True, output=f"Moved {p} -> {d}")

        if action == "copy":
            if dest is None:
                return ToolResult(ok=False, error="'dest' is required for copy")
            d = _safe_path(dest)
            if not p.exists():
                return ToolResult(ok=False, error=f"{p} does not exist")
            d.parent.mkdir(parents=True, exist_ok=True)
            if p.is_dir():
                shutil.copytree(p, d, dirs_exist_ok=True)
            else:
                shutil.copy2(p, d)
            return ToolResult(ok=True, output=f"Copied {p} -> {d}")

        if action == "delete":
            if not p.exists():
                return ToolResult(ok=False, error=f"{p} does not exist")
            if p.is_dir():
                shutil.rmtree(p)
            else:
                p.unlink()
            return ToolResult(ok=True, output=f"Deleted {p}")

        if action == "search":
            if not p.exists() or not p.is_dir():
                return ToolResult(ok=False, error=f"{p} is not a directory")
            pat = pattern or "*"
            matches = []
            for root, _dirs, files in os.walk(p):
                for f in files:
                    if fnmatch.fnmatch(f, pat):
                        matches.append(str(Path(root) / f))
            return ToolResult(ok=True, output=matches)

        if action == "zip":
            if dest is None:
                return ToolResult(ok=False, error="'dest' is required for zip")
            d = _safe_path(dest)
            d.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(d, "w", zipfile.ZIP_DEFLATED) as zf:
                if p.is_dir():
                    for root, _dirs, files in os.walk(p):
                        for f in files:
                            full = Path(root) / f
                            zf.write(full, full.relative_to(p.parent))
                else:
                    zf.write(p, p.name)
            return ToolResult(ok=True, output=f"Created archive {d}")

        if action == "unzip":
            if dest is None:
                return ToolResult(ok=False, error="'dest' is required for unzip")
            d = _safe_path(dest)
            d.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(p) as zf:
                zf.extractall(d)
            return ToolResult(ok=True, output=f"Extracted {p} -> {d}")

        return ToolResult(ok=False, error=f"Unknown action '{action}'")
