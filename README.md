# JARVIS — Personal AI Assistant (Core Build)

A real, working core of an autonomous personal assistant: a planning
"brain" (Gemini function-calling, with a deterministic offline fallback),
a set of genuinely functional tools (files, documents, system info, web
research, app launching, computer control, voice), persistent memory, a
local REST/WebSocket API, and a premium dark/cyan web UI.

## What this is, honestly

The original uploaded project (`Jarvis-AI-main.zip`) is a small hobby
repo: a ~600-line Windows script, a standalone Flutter file, and an empty
"vision" placeholder — not a framework to extend. The brief asked for a
production-grade assistant with 17 subsystems (voice, full desktop/browser
control, a complete plugin architecture, premium UI, API server with
auth/rate-limiting, self-improvement monitoring, etc.) — realistically
weeks of work for a team, not one pass.

This delivery is **round 1**: a genuinely functional core, not a mockup.
Every tool below either runs and is unit-tested, or honestly reports why
it can't run in a given environment (e.g. no display, no microphone) —
nothing here pretends to succeed without having actually run.

### What works right now, verified by the automated test suite (40 passing tests)
- **Brain / planner**: understands a command, builds a multi-step plan,
  executes each step, verifies the real result, retries once on
  transient-looking failures, and reports what actually happened.
  Works with **no API key** via a deterministic rule-based planner
  (screenshots, opening apps, system stats, file ops, web search, and the
  flagship "search X → write a PDF report → save it" workflow) — install
  a `GEMINI_API_KEY` to upgrade to full natural-language understanding
  (English/Hindi/Hinglish, arbitrary multi-step commands).
- **File management**: create/rename/move/copy/delete/search/zip/unzip —
  real filesystem operations, with destructive actions gated behind
  confirmation.
- **Documents**: generates real, openable PDF (`reportlab`), Word
  (`python-docx`) and Excel (`openpyxl`) files.
- **System monitoring**: live CPU/RAM/battery/storage via `psutil`.
- **App discovery & launching**: scans the real OS (Windows Start Menu /
  macOS `/Applications` / Linux `.desktop` + `PATH`) and launches by name.
- **Web research**: real web search + page fetch/extraction; refuses to
  bypass CAPTCHAs or logins (reports the block instead).
- **Persistent memory**: SQLite-backed, with full inspect/correct/delete
  controls, exposed via the API and the UI's memory panel.
- **Permission gate**: deleting files, and anything touching
  `computer_control`, is blocked until explicitly confirmed.
- **Execution log**: every step (success or failure) is recorded to
  `~/.jarvis/logs/execution.jsonl` and viewable via `/logs`.

### What is real code but **can only be verified on your own machine**
This sandbox has no display, no microphone, and no speakers, so these
could not be exercised end-to-end here — but they are complete,
real implementations against standard libraries, not stubs:
- **Computer control** (`pyautogui`/`pygetwindow`/`pyperclip`): mouse,
  keyboard, window management, screenshots, clipboard.
- **Voice** (`SpeechRecognition` + `pyttsx3`): listens in bounded chunks
  and checks for your wake word (default "Hey Jarvis"), speech-to-text,
  text-to-speech. Note: this is **not** a low-power offline wake-word
  model (like Porcupine) — it's real, working short-cycle STT polling,
  which is simpler to set up but keeps the mic active while listening.
  Say "see `jarvis/tools/voice.py`'s docstring" if you want the detail.
- Both modules detect their own missing dependency/hardware and report a
  clear reason instead of crashing or silently "succeeding".

### Explicitly NOT built in this round (next rounds)
Browser automation (Playwright-driven, not just the Chrome-launch covered
by app_launcher), calendar/email integrations, scheduled/recurring tasks,
a dedicated coding assistant tool, self-improvement/model-switching, and
a packaged installer. These are real, substantial subsystems each — tell
me which to build next and I'll do the same "real code + real tests"
treatment on them.

## Install

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # then edit .env: add your GEMINI_API_KEY
```

PyAudio (needed for voice) sometimes needs an extra step — see the note
at the bottom of `requirements.txt` for your OS.

## Run

```bash
python run.py                 # API server + web UI at http://127.0.0.1:8777
python run.py --cli           # terminal chat loop, no server
python run.py --voice         # always-listening voice loop ("Hey Jarvis ...")
```

Open `http://127.0.0.1:8777` for the UI: chat box, mic button (uses your
browser's own speech recognition), live task/tool activity panel, memory
browser, and tool health status.

By default the API binds to `127.0.0.1` only. To reach it from another
device on your network, set in `.env`:
```
JARVIS_ALLOW_REMOTE=true
JARVIS_API_KEY=<a long random string>
```
The server refuses to start remote access without a key.

## Install it as an app on your phone (PWA — no APK needed)

There's no real way to compile an `.apk` without the Android SDK/build
tools, which aren't available here. Instead, the web UI is a full PWA
(manifest + service worker + app icon), which gets you a real installed
app icon and standalone window on Android (and iOS) with zero build step:

1. On the computer running JARVIS, set in `.env`:
   ```
   JARVIS_API_HOST=0.0.0.0
   JARVIS_ALLOW_REMOTE=true
   JARVIS_API_KEY=<a long random string>
   ```
   then `python run.py` and find that computer's LAN IP (`ipconfig` on
   Windows, `ifconfig`/`ip addr` on macOS/Linux) — e.g. `192.168.1.23`.
2. On your Android phone (same Wi-Fi), open Chrome and go to
   `http://192.168.1.23:8777`.
3. Chrome will offer **"Install app"** (or use the ⋮ menu → *Add to Home
   screen* / tap the "Install app" button that appears in the top bar).
4. It now opens from your home screen like a normal app — full screen,
   its own icon, works offline for the UI shell itself (the chat/tools
   still need the backend reachable, same as any client-server app).

## Real .apk (Android Studio / GitHub Actions)

`android-app/` is a complete Android Studio project (Kotlin, real code,
not a mockup) that wraps this same UI in a native app with its own icon.
It could not be *compiled* in this sandbox (no Android SDK, and network
access here is restricted to plain package registries — a direct test
confirmed `dl.google.com` is blocked, which the Android Gradle Plugin
needs). See `android-app/README.md` for two real ways to get the actual
`.apk`: build it yourself in Android Studio, or push this repo to GitHub
and let GitHub Actions' own build-apk workflow (already included) compile
it for you and hand you the file as a downloadable build artifact —
no Android Studio required for that second path.

## Test

```bash
pytest -q
```
40 tests cover memory, every file/document/system/app tool, the planner
(including the exact example workflow from the spec), and the brain's
permission-gating/retry/logging behavior. API tests
(`tests/test_api.py`) additionally need `fastapi`/`httpx` installed and
are skipped (not silently passed) if they aren't — see `TESTING_REPORT.md`
for exactly what ran and what didn't.

## API quick reference (full interactive docs at `/docs` once running)

| Method & path | What it does |
|---|---|
| `GET /health` | liveness + whether the LLM planner is configured |
| `GET /tools` | every tool + whether its dependencies are available right now |
| `POST /chat` | `{"message": "...", "confirm_dangerous": false}` → runs one turn |
| `WS /ws/chat` | same, but streams `thinking` → `plan` → `step` (per tool call) → `done` events |
| `GET /memory` | list stored memories (optional `?kind=`) |
| `POST /memory` | `{"kind": "...", "value": ..., "key": "..."}` |
| `PUT /memory/{id}` | correct a memory's value |
| `DELETE /memory/{id}` / `DELETE /memory` | forget one / forget all |
| `GET /logs?n=100` | tail of the execution log |

All endpoints except `/health` require the `X-API-Key` header *if and
only if* `JARVIS_API_KEY` is set.

## Architecture

```
jarvis/
  config.py            # env-driven settings, .env support
  memory/store.py       # SQLite persistent memory, CRUD
  tools/                # one file per capability (the "plugin system")
    base.py              # Tool/ToolRegistry base classes + schemas
    files.py, system_info.py, documents.py, web_research.py,
    apps.py, computer_control.py, voice.py
  agent/
    planner.py            # Gemini function-calling + offline fallback
    brain.py               # plan -> execute -> verify -> retry -> report
    permissions.py          # confirmation gate for sensitive actions
    logging_utils.py         # execution_log.jsonl
  api/
    server.py              # FastAPI app factory (create_app)
    auth.py, rate_limit.py
  web/                    # the dark/cyan UI (index.html, app.js, styles.css)
run.py                  # --cli / --voice / server entrypoints
tests/                  # pytest suite (see TESTING_REPORT.md)
```

Adding a new capability means writing one new `Tool` subclass in
`jarvis/tools/` and registering it in `jarvis/tools/__init__.py` — the
brain, the API and the UI all pick it up automatically through the
registry; nothing else needs to change.
