"""
Permission-based execution gate (requirement #12).

The spec explicitly requires explicit confirmation before:
  deleting important files, sending emails/messages, making purchases,
  publishing content, transferring money, changing security settings,
  executing potentially destructive commands.

This module is the single place that decides "does this step need a human
yes before it runs?" — tools themselves stay simple; the brain consults
this gate before calling tool.execute() for anything matching these
categories.
"""
from __future__ import annotations

from dataclasses import dataclass

# (tool_name, action_value-or-None) -> category label. action is matched
# against the 'action' kwarg when the tool takes one; None means "any call
# to this tool is sensitive" (e.g. computer_control, which can click/type
# anywhere).
_SENSITIVE: dict[tuple[str, str | None], str] = {
    ("file_manager", "delete"): "deleting files",
    ("computer_control", None): "controlling your mouse/keyboard/screen",
}


@dataclass
class ConfirmationRequired(Exception):
    tool_name: str
    category: str
    args: dict

    def __str__(self) -> str:
        return f"Confirmation required before '{self.category}' ({self.tool_name})"


def needs_confirmation(tool_name: str, args: dict, tool_dangerous: bool) -> str | None:
    """Return a human-readable category string if this call needs explicit
    user confirmation first, else None."""
    action = args.get("action")
    if (tool_name, action) in _SENSITIVE:
        return _SENSITIVE[(tool_name, action)]
    if (tool_name, None) in _SENSITIVE:
        return _SENSITIVE[(tool_name, None)]
    if tool_dangerous and "confirmed" not in args:
        return f"running '{tool_name}'"
    return None


def already_confirmed(args: dict) -> bool:
    return bool(args.get("confirmed") or args.get("user_confirmed"))
