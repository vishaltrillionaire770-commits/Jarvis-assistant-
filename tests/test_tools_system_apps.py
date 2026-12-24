import pytest

from jarvis.tools.apps import AppLauncherTool
from jarvis.tools.system_info import SystemMonitorTool


def test_system_monitor_all():
    pytest.importorskip("psutil")
    r = SystemMonitorTool().execute(action="all")
    assert r.ok
    assert set(["cpu", "ram", "battery", "storage"]) <= set(r.output.keys())
    assert "percent" in r.output["cpu"]


def test_system_monitor_single():
    pytest.importorskip("psutil")
    r = SystemMonitorTool().execute(action="ram")
    assert r.ok
    assert "percent" in r.output


def test_app_discover_runs_without_crashing():
    r = AppLauncherTool().execute(action="discover")
    assert r.ok
    assert isinstance(r.output, list)


def test_app_open_unknown_app_reports_clear_error():
    r = AppLauncherTool().execute(action="open", name="definitely-not-a-real-app-xyz")
    assert not r.ok
    assert "not found" in r.error
