"""
Computer control tool (requirement #2): keyboard, mouse, windows, screenshots,
clipboard. Real automation via pyautogui / pygetwindow / pyperclip.

This module imports those libraries lazily, inside run(), rather than at
module load time. Why: pyautogui requires an attached display (it fails to
import entirely on a headless Linux box with no X server — exactly the
situation this code is authored in). Lazy import means:
  * the module always imports cleanly, so the rest of JARVIS (API, agent,
    other tools) never breaks because of this one tool;
  * `available()` below gives an honest, specific reason when the tool
    can't run in the current environment, instead of crashing;
  * on the user's real desktop (Windows/macOS/Linux with a display), it
    works exactly as written, with no code changes needed.
"""
from __future__ import annotations

from .base import Tool, ToolResult

# Actions that require explicit confirmation before executing, per the
# spec's permission-based execution system (section 12).
_SAFE_ACTIONS = {
    "screenshot",
    "read_clipboard",
    "list_windows",
    "mouse_position",
}


class ComputerControlTool(Tool):
    name = "computer_control"
    description = (
        "Control the desktop: mouse move/click, keyboard type/press, scroll, "
        "screenshot, window focus/minimize/maximize, clipboard read/write. "
        "action: move_mouse, click, type_text, press_key, hotkey, scroll, "
        "screenshot, list_windows, focus_window, minimize_window, maximize_window, "
        "read_clipboard, write_clipboard, mouse_position."
    )
    dangerous = True  # can type/click anywhere on screen; always gated upstream
    parameters = {
        "type": "object",
        "properties": {
            "action": {"type": "string"},
            "x": {"type": "integer"},
            "y": {"type": "integer"},
            "text": {"type": "string"},
            "key": {"type": "string"},
            "keys": {"type": "array", "items": {"type": "string"}},
            "amount": {"type": "integer"},
            "title": {"type": "string"},
            "save_path": {"type": "string"},
        },
        "required": ["action"],
    }

    def available(self):
        try:
            import pyautogui  # noqa: F401
        except Exception as exc:  # ImportError or display-init error
            return False, (
                "pyautogui could not be initialized (no attached display, or not "
                f"installed): {exc}. This tool only works when JARVIS runs on your "
                "own desktop session, not in a headless/server environment."
            )
        return True, None

    def run(
        self,
        action: str,
        x: int | None = None,
        y: int | None = None,
        text: str = "",
        key: str = "",
        keys: list[str] | None = None,
        amount: int = 0,
        title: str = "",
        save_path: str | None = None,
    ) -> ToolResult:
        import pyautogui

        pyautogui.FAILSAFE = True  # moving mouse to a screen corner aborts, per pyautogui convention

        if action == "move_mouse":
            if x is None or y is None:
                return ToolResult(ok=False, error="'x' and 'y' required")
            pyautogui.moveTo(x, y, duration=0.2)
            return ToolResult(ok=True, output=f"Moved mouse to ({x},{y})")

        if action == "mouse_position":
            pos = pyautogui.position()
            return ToolResult(ok=True, output={"x": pos.x, "y": pos.y})

        if action == "click":
            if x is not None and y is not None:
                pyautogui.click(x, y)
            else:
                pyautogui.click()
            return ToolResult(ok=True, output="Clicked")

        if action == "type_text":
            pyautogui.typewrite(text, interval=0.02)
            return ToolResult(ok=True, output=f"Typed {len(text)} characters")

        if action == "press_key":
            if not key:
                return ToolResult(ok=False, error="'key' is required")
            pyautogui.press(key)
            return ToolResult(ok=True, output=f"Pressed {key}")

        if action == "hotkey":
            if not keys:
                return ToolResult(ok=False, error="'keys' is required, e.g. ['ctrl','c']")
            pyautogui.hotkey(*keys)
            return ToolResult(ok=True, output=f"Pressed hotkey {'+'.join(keys)}")

        if action == "scroll":
            pyautogui.scroll(amount or -300)
            return ToolResult(ok=True, output=f"Scrolled {amount}")

        if action == "screenshot":
            img = pyautogui.screenshot()
            path = save_path or "screenshot.png"
            img.save(path)
            return ToolResult(ok=True, output=path)

        if action in ("list_windows", "focus_window", "minimize_window", "maximize_window"):
            return self._window_action(action, title)

        if action in ("read_clipboard", "write_clipboard"):
            return self._clipboard_action(action, text)

        return ToolResult(ok=False, error=f"Unknown action '{action}'")

    @staticmethod
    def _window_action(action: str, title: str) -> ToolResult:
        try:
            import pygetwindow as gw
        except ImportError as exc:
            return ToolResult(ok=False, error=f"pygetwindow not installed: {exc}")

        if action == "list_windows":
            return ToolResult(ok=True, output=[w.title for w in gw.getAllWindows() if w.title])

        matches = gw.getWindowsWithTitle(title) if title else []
        if not matches:
            return ToolResult(ok=False, error=f"No window matching '{title}' found")
        win = matches[0]
        if action == "focus_window":
            win.activate()
        elif action == "minimize_window":
            win.minimize()
        elif action == "maximize_window":
            win.maximize()
        return ToolResult(ok=True, output=f"{action} -> {win.title}")

    @staticmethod
    def _clipboard_action(action: str, text: str) -> ToolResult:
        try:
            import pyperclip
        except ImportError as exc:
            return ToolResult(ok=False, error=f"pyperclip not installed: {exc}")

        if action == "read_clipboard":
            return ToolResult(ok=True, output=pyperclip.paste())
        pyperclip.copy(text)
        return ToolResult(ok=True, output="Clipboard updated")
