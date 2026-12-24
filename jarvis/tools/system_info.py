"""
System monitoring tool (CPU, RAM, battery, storage) — requirement #2/#12.
Uses psutil, which is cross-platform (Windows/macOS/Linux) and already in
requirements.txt.
"""
from __future__ import annotations

from .base import Tool, ToolResult


class SystemMonitorTool(Tool):
    name = "system_monitor"
    description = (
        "Report live system information: action one of "
        "'cpu', 'ram', 'battery', 'storage', 'all'."
    )
    requires = ["psutil"]
    parameters = {
        "type": "object",
        "properties": {"action": {"type": "string", "enum": ["cpu", "ram", "battery", "storage", "all"]}},
        "required": ["action"],
    }

    def run(self, action: str = "all") -> ToolResult:
        import psutil

        def cpu():
            return {
                "percent": psutil.cpu_percent(interval=0.3),
                "cores_logical": psutil.cpu_count(logical=True),
                "cores_physical": psutil.cpu_count(logical=False),
            }

        def ram():
            m = psutil.virtual_memory()
            return {
                "total_gb": round(m.total / 2**30, 2),
                "used_gb": round(m.used / 2**30, 2),
                "percent": m.percent,
            }

        def battery():
            b = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
            if b is None:
                return {"available": False}
            return {
                "available": True,
                "percent": b.percent,
                "plugged_in": b.power_plugged,
                "secs_left": None if b.secsleft in (-1, None) else b.secsleft,
            }

        def storage():
            disks = []
            for part in psutil.disk_partitions(all=False):
                try:
                    usage = psutil.disk_usage(part.mountpoint)
                except (PermissionError, OSError):
                    continue
                disks.append(
                    {
                        "device": part.device,
                        "mountpoint": part.mountpoint,
                        "total_gb": round(usage.total / 2**30, 2),
                        "used_gb": round(usage.used / 2**30, 2),
                        "percent": usage.percent,
                    }
                )
            return disks

        mapping = {"cpu": cpu, "ram": ram, "battery": battery, "storage": storage}
        if action == "all":
            return ToolResult(ok=True, output={k: f() for k, f in mapping.items()})
        if action not in mapping:
            return ToolResult(ok=False, error=f"Unknown action '{action}'")
        return ToolResult(ok=True, output=mapping[action]())
