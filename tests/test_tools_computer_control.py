from jarvis.tools.computer_control import ComputerControlTool


def test_graceful_either_way(tmp_path):
    """This tool depends on pyautogui + an attached display. In this sandbox
    (headless, no pyautogui installed) it must report unavailable with a
    clear reason rather than crash. On the user's real desktop, once
    pyautogui is installed, it should actually take a screenshot. Either
    outcome is acceptable here -- what's NOT acceptable is an unhandled
    exception or a silent wrong success."""
    tool = ComputerControlTool()
    ok, reason = tool.available()

    if not ok:
        assert reason
        r = tool.execute(action="screenshot")
        assert not r.ok
        assert "unavailable" in r.error.lower()
    else:
        out = tmp_path / "shot.png"
        r = tool.execute(action="screenshot", save_path=str(out))
        assert r.ok
        assert out.exists() and out.stat().st_size > 0


def test_unknown_action_is_rejected_not_crashed():
    tool = ComputerControlTool()
    r = tool.execute(action="launch_the_nukes")
    assert not r.ok
