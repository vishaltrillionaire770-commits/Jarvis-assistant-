# Testing report

Environment this was tested in: headless Linux sandbox, Python 3.13, no
network access to install new packages, no display, no microphone. Ran
`pytest -q -rs` from the project root.

## Result

```
40 passed, 1 skipped in ~1.1s
```

## What was verified, and how

| Area | File | Verified |
|---|---|---|
| Memory store | `tests/test_memory.py` | remember/recall, key-based upsert, correct, forget, forget-all, complex (dict) values — all against a real temp SQLite file. |
| File manager tool | `tests/test_tools_files.py` | create/read/list/copy/move/delete/search/zip/unzip against a real temp directory; delete is confirmed to be blocked without `confirmed=true` and to actually remove the file once confirmed; unknown action and missing-file cases return a clean error, not a crash. |
| Document generator | `tests/test_tools_documents.py` | real PDF (magic-byte checked), DOCX and XLSX files are produced and non-empty, using the actually-installed `reportlab`/`python-docx`/`openpyxl` in this sandbox. |
| System monitor | `tests/test_tools_system_apps.py` | real `psutil` CPU/RAM/battery/storage read from *this* machine. |
| App launcher (discovery) | `tests/test_tools_system_apps.py` | real scan of this Linux sandbox's `.desktop` dirs/PATH; unknown app name returns a clear "not found" error listing what *was* found, rather than failing silently. |
| Computer control | `tests/test_tools_computer_control.py` | confirmed this sandbox correctly reports "unavailable" (no pyautogui/display) with a specific reason, with no crash. The same test is written to instead actually take a screenshot if run where pyautogui+a display are present (i.e. on your desktop) — see "Not verified" below. |
| Planner (fallback/offline mode) | `tests/test_planner_fallback.py` | every documented fallback pattern (screenshot, open app/URL, system info sub-types, create folder, delete, search, Hinglish "X kholo"), including the **exact flagship multi-step example from the spec** ("search trends → PDF report → save to folder") and that app/path names are never case-mangled. Also confirms an unrecognized command asks for clarification instead of guessing. |
| Agent brain | `tests/test_agent_brain.py` | dangerous actions (delete, computer_control) are blocked by the permission gate by default and only proceed once a confirm_fn approves them (and the file is genuinely not deleted in the blocked case, genuinely deleted in the approved case); an unknown tool in a plan is reported, not crashed; a transient-looking tool error ("Connection timeout...") triggers exactly one retry and succeeds on the second attempt; every stage of a turn is written to the execution log; completed turns are written to memory as `past_task`. |

## What was NOT runnable here, and why

| Area | Reason | What to do |
|---|---|---|
| `tests/test_api.py` (FastAPI endpoints, auth, rate limiting) | `fastapi`/`httpx` are not installed and this sandbox has no network access to install them. The test file uses `pytest.importorskip`, so it reports **SKIPPED with that reason**, not a false pass. | `pip install -r requirements.txt` on a machine with network access, then `pytest tests/test_api.py -v`. The server code itself (`jarvis/api/server.py`) was read through carefully for correctness but, unlike everything in the table above, has not been executed. |
| Computer control's actual mouse/keyboard/screenshot behavior | No display or `pyautogui` in this sandbox. | Run `pytest tests/test_tools_computer_control.py -v` on your desktop after `pip install pyautogui pygetwindow pyperclip` — the same test will then exercise a real screenshot instead of the unavailable-path. |
| Voice (wake word, STT, TTS) | No microphone/speakers, and `SpeechRecognition`/`pyttsx3`/`PyAudio` are not installed here. | `python run.py --voice` on your machine after installing the voice dependencies (see `requirements.txt` notes for PyAudio's OS-specific install step). |
| Gemini-based planning (vs. the offline fallback) | No `GEMINI_API_KEY` and no network access to Google's API from here. | Set `GEMINI_API_KEY` in `.env` and run `python run.py --cli`; the startup message will say whether it picked up the LLM planner or the fallback. |
| Web research against the live internet | This sandbox's egress is restricted to package registries, not arbitrary sites. | `pytest tests/test_tools_system_apps.py` doesn't cover this; manually try `python -c "from jarvis.tools.web_research import WebResearchTool; print(WebResearchTool().execute(action='search', query='test'))"` on a machine with normal internet access. |
| Web UI's live behavior (chat, WebSocket streaming, confirm cards) | Needs the FastAPI server running, which needs `fastapi`/`uvicorn` installed. | The static layout/CSS was rendered and screenshotted during development to confirm the dark/cyan design and layout actually render; the live data-flow (fetch/WebSocket calls) needs the real server running — `python run.py` then open `http://127.0.0.1:8777`. |

## Bugs caught and fixed during this testing pass
- The fallback planner was lower-casing the entire command before
  extracting values, which silently mangled app names, file names and
  paths (e.g. `TestFolder` → `testfolder`). Fixed by matching on the
  original-case text and reserving the lower-cased copy for keyword
  detection only; covered by
  `test_open_app_intent_preserves_case`/`test_create_folder_intent_preserves_case_and_path`.
- The Hinglish verb substitution was applied to a separate lower-cased
  string that regex extraction never looked at, so e.g. "chrome kholo"
  matched nothing. Fixed by substituting in place on the working text, and
  added SOV-order handling (`"<app> open"`, from Hindi object-verb order)
  since Hinglish commands don't always follow English word order.

## Honesty note
No feature in this project is marked "done" anywhere in the code or docs
without an accompanying automated test, except the pieces listed in the
"NOT runnable here" table above, which are explicitly called out as
unverified-in-this-environment rather than claimed working.
