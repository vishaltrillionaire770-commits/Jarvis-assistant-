"""
Application discovery & launching tool (requirement #3).

Real, OS-native logic for all three platforms:
 - Windows: scans the Start Menu .lnk shortcuts (user + all-users) to build
   a name -> path map, and launches with os.startfile.
 - macOS: scans /Applications and ~/Applications for .app bundles.
 - Linux: scans standard .desktop directories (and PATH) — this is also
   what makes the discovery logic exercisable/testable in this sandbox.

Results are cached in memory per-process and can be refreshed on demand.
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import webbrowser
from pathlib import Path

from .base import Tool, ToolResult


def _discover_windows() -> dict[str, str]:
    apps: dict[str, str] = {}
    start_menu_dirs = [
        Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Microsoft/Windows/Start Menu/Programs",
        Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs" if os.environ.get("APPDATA") else None,
    ]
    for d in start_menu_dirs:
        if not d or not d.exists():
            continue
        for lnk in d.rglob("*.lnk"):
            apps[lnk.stem.lower()] = str(lnk)
    return apps


def _discover_macos() -> dict[str, str]:
    apps: dict[str, str] = {}
    for base in (Path("/Applications"), Path.home() / "Applications"):
        if not base.exists():
            continue
        for app in base.glob("*.app"):
            apps[app.stem.lower()] = str(app)
    return apps


def _discover_linux() -> dict[str, str]:
    apps: dict[str, str] = {}
    desktop_dirs = [
        Path("/usr/share/applications"),
        Path("/usr/local/share/applications"),
        Path.home() / ".local/share/applications",
    ]
    for d in desktop_dirs:
        if not d.exists():
            continue
        for entry in d.glob("*.desktop"):
            name = entry.stem.lower()
            apps[name] = str(entry)
    # Also include anything directly runnable on PATH as a fallback.
    for common in ("firefox", "chromium", "google-chrome", "code", "gnome-terminal", "nautilus"):
        path = shutil.which(common)
        if path:
            apps.setdefault(common, path)
    return apps


class AppLauncherTool(Tool):
    name = "app_launcher"
    description = (
        "Discover and launch installed applications by common name, or open files/URLs "
        "with the default application/browser. action: 'discover' | 'open' | 'open_path'. "
        "'open' takes a fuzzy app 'name'. 'open_path' opens a file or URL with the OS default handler."
    )
    parameters = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["discover", "open", "open_path"]},
            "name": {"type": "string"},
            "path_or_url": {"type": "string"},
        },
        "required": ["action"],
    }

    _cache: dict[str, str] | None = None

    def _apps(self, refresh: bool = False) -> dict[str, str]:
        if self._cache is not None and not refresh:
            return self._cache
        system = platform.system()
        if system == "Windows":
            apps = _discover_windows()
        elif system == "Darwin":
            apps = _discover_macos()
        else:
            apps = _discover_linux()
        AppLauncherTool._cache = apps
        return apps

    def run(self, action: str, name: str | None = None, path_or_url: str | None = None) -> ToolResult:
        if action == "discover":
            apps = self._apps(refresh=True)
            return ToolResult(ok=True, output=sorted(apps.keys()))

        if action == "open":
            if not name:
                return ToolResult(ok=False, error="'name' is required for open")
            apps = self._apps()
            key = name.strip().lower()
            match = apps.get(key)
            if not match:
                # fuzzy: substring match
                candidates = [k for k in apps if key in k or k in key]
                if not candidates:
                    return ToolResult(
                        ok=False,
                        error=f"Application '{name}' was not found on this system. "
                        f"Known apps include: {sorted(apps.keys())[:15]}",
                    )
                match = apps[candidates[0]]
            return self._launch(match)

        if action == "open_path":
            if not path_or_url:
                return ToolResult(ok=False, error="'path_or_url' is required for open_path")
            return self._launch(path_or_url)

        return ToolResult(ok=False, error=f"Unknown action '{action}'")

    @staticmethod
    def _launch(target: str) -> ToolResult:
        system = platform.system()
        try:
            if target.startswith(("http://", "https://")):
                webbrowser.open(target)
                return ToolResult(ok=True, output=f"Opened URL {target} in default browser")
            if system == "Windows":
                os.startfile(target)  # type: ignore[attr-defined]
            elif system == "Darwin":
                subprocess.Popen(["open", target])
            else:
                if target.endswith(".desktop"):
                    subprocess.Popen(["gtk-launch", Path(target).stem])
                else:
                    subprocess.Popen([target])
            return ToolResult(ok=True, output=f"Launched {target}")
        except FileNotFoundError:
            return ToolResult(ok=False, error=f"Could not find or launch '{target}' on this system")
        except OSError as exc:
            return ToolResult(ok=False, error=f"Failed to launch '{target}': {exc}")
