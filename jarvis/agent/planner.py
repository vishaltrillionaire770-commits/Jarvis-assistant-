"""
Planner: turns one natural-language command into a concrete multi-step
plan of tool calls (requirement #1/#8).

Two modes, chosen automatically:

1. LLM mode (preferred) — uses Gemini's function-calling to understand
   English/Hindi/Hinglish, hold conversational context, and decide which
   tool(s) to call and in what order. This is where real natural-language
   understanding comes from; it needs GEMINI_API_KEY.

2. Fallback rule-based mode — a small, deterministic keyword/regex parser
   that still does something genuinely useful (open an app, take a
   screenshot, report system stats, run the flagship "research + PDF
   report" workflow, basic Hindi/Hinglish verb recognition) with **no**
   external dependency or network call. This exists so that:
     - the planner is fully unit-testable in any environment (including
       this sandbox, which has no network access to Gemini);
     - JARVIS still does real work out of the box before the user has
       configured an API key, instead of being dead on arrival.

The two modes share the exact same output shape (`Plan`/`PlanStep`), so
the agent brain in brain.py doesn't need to know or care which one ran.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Optional

from ..tools.base import ToolRegistry

# Minimal Hindi/Hinglish verb -> English verb hints, used only by the
# fallback parser. The LLM planner handles Hindi/Hinglish properly on its
# own via the model's native multilingual understanding; this dictionary
# is a best-effort patch for when no LLM is configured, not a translator.
_HINGLISH_HINTS = {
    "kholo": "open",
    "khol": "open",
    "khol do": "open",
    "banao": "create",
    "bana do": "create",
    "dikhao": "show",
    "dikha do": "show",
    "dhundo": "search",
    "dhoondo": "search",
    "delete kardo": "delete",
    "hatao": "delete",
    "band karo": "close",
}


@dataclass
class PlanStep:
    tool: str
    args: dict[str, Any] = field(default_factory=dict)
    why: str = ""


@dataclass
class Plan:
    steps: list[PlanStep]
    clarification_needed: Optional[str] = None
    summary: str = ""

    def to_dict(self) -> dict:
        return {
            "steps": [s.__dict__ for s in self.steps],
            "clarification_needed": self.clarification_needed,
            "summary": self.summary,
        }


SYSTEM_INSTRUCTION = """You are the planning module of JARVIS, a personal AI assistant.
You understand English, Hindi, and Hinglish (romanized Hindi/English mix).
Given the user's command and the available tools, decide the smallest
sequence of tool calls that accomplishes it. Rules:
- Break multi-step requests (e.g. "search X, then make a PDF report, then
  save it") into an ordered list of tool calls.
- Only ask a clarifying question when something genuinely cannot be
  inferred (e.g. an ambiguous file path with no sensible default) -- do
  not ask about things you can reasonably default.
- Never invent a tool that was not given to you.
- Respond ONLY as a function call / tool call per step, or, if you must
  ask the user something first, respond in plain text with your question.
"""


class Planner:
    def __init__(self, registry: ToolRegistry, gemini_api_key: str = "", gemini_model: str = "gemini-2.0-flash"):
        self.registry = registry
        self.gemini_api_key = gemini_api_key
        self.gemini_model = gemini_model

    def llm_available(self) -> tuple[bool, Optional[str]]:
        if not self.gemini_api_key:
            return False, "GEMINI_API_KEY is not set"
        try:
            import google.generativeai  # noqa: F401
        except ImportError as exc:
            return False, f"google-generativeai not installed: {exc}"
        return True, None

    # ------------------------------------------------------------------
    def plan(self, command: str, history: list[dict] | None = None, memories: list[dict] | None = None) -> Plan:
        ok, _reason = self.llm_available()
        if ok:
            try:
                return self._plan_with_gemini(command, history or [], memories or [])
            except Exception as exc:  # network/model errors: fall back rather than crash
                return self._plan_fallback(command, fallback_note=f"(LLM planning failed: {exc}; used fallback)")
        return self._plan_fallback(command)

    # ------------------------------------------------------------------
    def _plan_with_gemini(self, command: str, history: list[dict], memories: list[dict]) -> Plan:
        import google.generativeai as genai

        genai.configure(api_key=self.gemini_api_key)

        tool_decls = [
            {"name": t["name"], "description": t["description"], "parameters": t["parameters"]}
            for t in self.registry.schemas()
        ]
        model = genai.GenerativeModel(
            model_name=self.gemini_model,
            system_instruction=SYSTEM_INSTRUCTION,
            tools=[{"function_declarations": tool_decls}],
        )

        context_lines = [f"[memory] {m}" for m in memories]
        context_lines += [f"{h['role']}: {h['content']}" for h in history[-10:]]
        context_lines.append(f"user: {command}")
        prompt = "\n".join(context_lines)

        response = model.generate_content(prompt)
        steps: list[PlanStep] = []
        clarification = None
        for cand in response.candidates:
            for part in cand.content.parts:
                fc = getattr(part, "function_call", None)
                if fc and fc.name:
                    steps.append(PlanStep(tool=fc.name, args=dict(fc.args), why="selected by Gemini"))
        if not steps:
            # No tool call -> treat the model's text as a clarifying question / direct answer.
            clarification = response.text if hasattr(response, "text") else None
        return Plan(steps=steps, clarification_needed=clarification, summary="Planned via Gemini function-calling")

    # ------------------------------------------------------------------
    def _plan_fallback(self, command: str, fallback_note: str = "") -> Plan:
        # `text` keeps the user's original casing/spelling for anything that
        # becomes a path, app name or search query. `lower` is used ONLY to
        # decide which branch applies and for simple keyword membership
        # checks -- never to build an argument value, so a path like
        # "~/Documents/MyProject" is never silently lowercased.
        text = command.strip()
        for hinglish, english in _HINGLISH_HINTS.items():
            text = re.sub(re.escape(hinglish), english, text, flags=re.IGNORECASE)
        lower = text.lower()
        IC = re.IGNORECASE

        steps: list[PlanStep] = []

        # --- Flagship multi-step demo workflow -----------------------
        # "open chrome, search X, make/create a pdf report, save to <folder>"
        if ("search" in lower or "research" in lower) and ("pdf" in lower or "report" in lower):
            topic_match = re.search(r"(?:search(?:ing)?(?:\s+for)?|research)\s+(.+?)(?:,|\band\b|\bthen\b|$)", text, IC)
            topic = topic_match.group(1).strip() if topic_match else text
            folder_match = re.search(r"save (?:it |this )?(?:to|in)\s+(.+?)(?:$|\.)", text, IC)
            folder = folder_match.group(1).strip() if folder_match else "~/Documents"
            steps.append(PlanStep("web_research", {"action": "search", "query": topic}, "find information"))
            steps.append(
                PlanStep(
                    "document_generator",
                    {
                        "kind": "pdf",
                        "path": f"{folder}/{re.sub(r'[^a-zA-Z0-9_-]+', '_', topic)[:40]}_report.pdf",
                        "content": {"title": topic.title(), "sections": [{"heading": "Findings", "body": "__FILL_FROM_SEARCH__"}]},
                    },
                    "compile findings into a PDF report",
                )
            )
            return Plan(steps=steps, summary=f"Research '{topic}' and save a PDF report to {folder}. {fallback_note}".strip())

        # --- Single-intent commands -----------------------------------
        # Hindi/Hinglish is often SOV ("Chrome kholo" = "Chrome open", i.e.
        # object before verb), unlike English SVO ("open Chrome"). Check
        # that word order first so a translated Hinglish command like
        # "chrome open" (from "chrome kholo") still resolves correctly.
        sov_open = re.fullmatch(r"(.+?)\s+open\.?", text, IC)

        if "screenshot" in lower:
            steps.append(PlanStep("computer_control", {"action": "screenshot"}, "take a screenshot"))
        elif sov_open and not re.match(r"\bopen\b", text, IC):
            target = sov_open.group(1).strip()
            steps.append(PlanStep("app_launcher", {"action": "open", "name": target}, "open application"))
        elif m := re.search(r"\bopen\s+(?:my\s+)?(.+)", text, IC):
            target = m.group(1).strip().rstrip(".")
            if target.lower().startswith(("http://", "https://", "www.")):
                steps.append(PlanStep("app_launcher", {"action": "open_path", "path_or_url": target}, "open URL"))
            elif "folder" in target.lower() or "/" in target or "\\" in target:
                steps.append(
                    PlanStep(
                        "app_launcher",
                        {"action": "open_path", "path_or_url": re.sub(r"\s+folder$", "", target, flags=IC)},
                        "open folder",
                    )
                )
            else:
                steps.append(PlanStep("app_launcher", {"action": "open", "name": target}, "open application"))
        elif any(k in lower for k in ("cpu", "ram", "memory", "battery", "storage", "disk", "performance", "system info")):
            action = "all"
            for k, a in (("cpu", "cpu"), ("ram", "ram"), ("memory", "ram"), ("battery", "battery"), ("storage", "storage"), ("disk", "storage")):
                if k in lower:
                    action = a
                    break
            steps.append(PlanStep("system_monitor", {"action": action}, "check system status"))
        elif m := re.search(r"\b(?:create|make)\s+(?:a\s+)?folder\s+(?:called\s+|named\s+)?([\w .-]+?)(?:\s+in\s+(.+))?$", text, IC):
            name, parent = m.group(1).strip(), (m.group(2) or "~").strip()
            steps.append(PlanStep("file_manager", {"action": "create_folder", "path": f"{parent}/{name}"}, "create folder"))
        elif m := re.search(r"\bdelete\s+(.+)", text, IC):
            steps.append(PlanStep("file_manager", {"action": "delete", "path": m.group(1).strip()}, "delete file/folder (requires confirmation)"))
        elif m := re.search(r"\bsearch(?:\s+for)?\s+(.+)", text, IC):
            steps.append(PlanStep("web_research", {"action": "search", "query": m.group(1).strip()}, "web search"))
        elif m := re.search(r"\bfind\s+(?:all\s+)?(.+?)\s+(?:in|under)\s+(.+)", text, IC):
            steps.append(PlanStep("file_manager", {"action": "search", "pattern": m.group(1).strip(), "path": m.group(2).strip()}, "find files"))

        if not steps:
            return Plan(
                steps=[],
                clarification_needed=(
                    "I didn't recognize a specific action in that command. Without an LLM "
                    "configured (GEMINI_API_KEY), I can only handle a fixed set of patterns: "
                    "open <app/url/folder>, take a screenshot, check cpu/ram/battery/storage, "
                    "create a folder, delete <path>, search <query>, find <pattern> in <path>, "
                    "or 'search X and make a PDF report, save to <folder>'. "
                    f"{fallback_note}"
                ).strip(),
                summary="No matching fallback pattern",
            )
        return Plan(steps=steps, summary=f"Fallback rule-based plan. {fallback_note}".strip())
