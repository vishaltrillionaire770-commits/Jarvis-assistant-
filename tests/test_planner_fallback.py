from jarvis.agent.planner import Planner
from jarvis.tools import build_default_registry


def make_planner():
    return Planner(build_default_registry())  # no gemini key -> fallback mode


def test_llm_unavailable_without_key():
    ok, reason = make_planner().llm_available()
    assert ok is False
    assert "GEMINI_API_KEY" in reason


def test_screenshot_intent():
    plan = make_planner().plan("take a screenshot")
    assert len(plan.steps) == 1
    assert plan.steps[0].tool == "computer_control"
    assert plan.steps[0].args["action"] == "screenshot"


def test_open_app_intent_preserves_case():
    plan = make_planner().plan("open Spotify")
    assert plan.steps[0].tool == "app_launcher"
    assert plan.steps[0].args["name"] == "Spotify"  # case preserved, not lowercased


def test_open_url_intent():
    plan = make_planner().plan("open https://Example.com/Page")
    step = plan.steps[0]
    assert step.tool == "app_launcher" and step.args["action"] == "open_path"
    assert step.args["path_or_url"] == "https://Example.com/Page"


def test_system_info_intent_specific():
    plan = make_planner().plan("what's my battery level")
    assert plan.steps[0].tool == "system_monitor"
    assert plan.steps[0].args["action"] == "battery"


def test_create_folder_intent_preserves_case_and_path():
    plan = make_planner().plan("create a folder called MyProject in ~/Documents")
    step = plan.steps[0]
    assert step.tool == "file_manager" and step.args["action"] == "create_folder"
    assert step.args["path"] == "~/Documents/MyProject"


def test_delete_intent_flagged_dangerous_via_action():
    plan = make_planner().plan("delete ~/Documents/old_report.pdf")
    step = plan.steps[0]
    assert step.tool == "file_manager" and step.args["action"] == "delete"
    assert step.args["path"] == "~/Documents/old_report.pdf"


def test_multi_step_research_report_workflow():
    plan = make_planner().plan(
        "search for the latest digital marketing trends, create a pdf report, save it to ~/Documents"
    )
    assert [s.tool for s in plan.steps] == ["web_research", "document_generator"]
    assert plan.steps[0].args["action"] == "search"
    assert plan.steps[1].args["kind"] == "pdf"
    assert "~/Documents" in plan.steps[1].args["path"]


def test_unrecognized_command_asks_for_clarification_not_guess():
    plan = make_planner().plan("do the thing with the stuff")
    assert plan.steps == []
    assert plan.clarification_needed is not None


def test_hinglish_open_command():
    plan = make_planner().plan("chrome kholo")
    assert plan.steps[0].tool == "app_launcher"
    assert plan.steps[0].args["action"] == "open"
