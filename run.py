#!/usr/bin/env python3
"""
JARVIS entrypoint.

    python run.py                 # start the API server + web UI
    python run.py --voice         # also start the always-listening voice loop
    python run.py --cli           # skip the server, just a terminal chat loop

The server binds to 127.0.0.1 by default. To expose it to other devices on
your network, set JARVIS_ALLOW_REMOTE=true and JARVIS_API_KEY=<something
long and random> in your .env first -- the server refuses to start remote
access without a key.
"""
from __future__ import annotations

import argparse
import sys

from jarvis.config import settings


def run_server(host: str, port: int) -> None:
    import uvicorn

    from jarvis.api import create_app

    problems = settings.validate_for_server()
    if problems:
        for p in problems:
            print(f"[CONFIG ERROR] {p}", file=sys.stderr)
        sys.exit(1)

    app = create_app(settings)
    print(f"JARVIS API + UI running at http://{host}:{port}  (docs at /docs)")
    uvicorn.run(app, host=host, port=port)


def run_cli() -> None:
    from jarvis.agent import ExecutionLog, JarvisBrain, Planner
    from jarvis.memory import MemoryStore
    from jarvis.tools import build_default_registry

    registry = build_default_registry()
    memory = MemoryStore(settings.data_dir / "memory.db")
    log = ExecutionLog(settings.data_dir)
    planner = Planner(registry, gemini_api_key=settings.gemini_api_key, gemini_model=settings.gemini_model)

    def confirm(category: str, step) -> bool:
        answer = input(f"JARVIS wants to do something sensitive ({category}: {step.tool} {step.args}). Allow? [y/N] ")
        return answer.strip().lower() == "y"

    brain = JarvisBrain(registry, planner, memory, log, confirm_fn=confirm)
    llm_ok, reason = planner.llm_available()
    print("JARVIS (CLI mode). Ctrl+C to quit.")
    if not llm_ok:
        print(f"[note] Running without an LLM ({reason}) -- using rule-based fallback planning.")
    while True:
        try:
            command = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not command:
            continue
        if command.lower() in ("quit", "exit"):
            break
        result = brain.handle(command)
        print(f"jarvis> {result.report}")


def run_voice() -> None:
    from jarvis.agent import ExecutionLog, JarvisBrain, Planner
    from jarvis.memory import MemoryStore
    from jarvis.tools import build_default_registry
    from jarvis.tools.voice import VoiceConfig, VoiceInterface

    registry = build_default_registry()
    memory = MemoryStore(settings.data_dir / "memory.db")
    log = ExecutionLog(settings.data_dir)
    planner = Planner(registry, gemini_api_key=settings.gemini_api_key, gemini_model=settings.gemini_model)
    brain = JarvisBrain(registry, planner, memory, log, confirm_fn=lambda cat, step: False)

    voice = VoiceInterface(VoiceConfig(wake_word=settings.wake_word, language=settings.voice_language), on_command=lambda text: None)
    ok, reason = voice.available()
    if not ok:
        print(f"[ERROR] Voice mode unavailable: {reason}")
        sys.exit(1)

    def on_command(text: str) -> None:
        print(f"[heard] {text}")
        result = brain.handle(text)
        print(f"[jarvis] {result.report}")
        try:
            voice.speak(result.report)
        except Exception as exc:  # noqa: BLE001
            print(f"[tts error] {exc}")

    voice.on_command = on_command
    voice.start_listening()
    print(f"Listening for '{settings.wake_word}'... Ctrl+C to stop.")
    try:
        while True:
            pass
    except KeyboardInterrupt:
        voice.stop_listening()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default=settings.api_host)
    parser.add_argument("--port", type=int, default=settings.api_port)
    parser.add_argument("--cli", action="store_true", help="terminal chat loop instead of the API server")
    parser.add_argument("--voice", action="store_true", help="always-listening voice loop instead of the API server")
    args = parser.parse_args()

    if args.cli:
        run_cli()
    elif args.voice:
        run_voice()
    else:
        run_server(args.host, args.port)
