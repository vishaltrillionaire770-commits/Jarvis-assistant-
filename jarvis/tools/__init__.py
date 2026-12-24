from .apps import AppLauncherTool
from .base import Tool, ToolRegistry, ToolResult
from .computer_control import ComputerControlTool
from .documents import DocumentGeneratorTool
from .files import FileManagerTool
from .system_info import SystemMonitorTool
from .web_research import WebResearchTool


def build_default_registry() -> ToolRegistry:
    """The full, real tool set. Each tool reports its own availability, so
    registering a tool whose optional dependency is missing is safe — it
    will simply return a clear error if invoked, rather than crashing
    anything else."""
    registry = ToolRegistry()
    for tool_cls in (
        FileManagerTool,
        SystemMonitorTool,
        DocumentGeneratorTool,
        WebResearchTool,
        AppLauncherTool,
        ComputerControlTool,
    ):
        registry.register(tool_cls())
    return registry


__all__ = [
    "Tool",
    "ToolResult",
    "ToolRegistry",
    "build_default_registry",
    "FileManagerTool",
    "SystemMonitorTool",
    "DocumentGeneratorTool",
    "WebResearchTool",
    "AppLauncherTool",
    "ComputerControlTool",
]
