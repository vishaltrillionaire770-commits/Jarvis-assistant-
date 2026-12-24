"""
Voice interface (requirement #6): wake word, continuous listening (user
controlled, never silently always-on), speech-to-text, text-to-speech,
Hindi/English support.

Design notes (important for honesty about what "wake word" means here):
  - True always-on wake-word detection normally uses a dedicated small
    model (e.g. Porcupine/openWakeWord) so the mic audio never has to be
    streamed to a cloud STT service continuously. To avoid bundling a
    proprietary wake-word engine, this implementation uses short rolling
    STT passes: it listens in bounded chunks and checks the transcript
    for the configured wake phrase (default "hey jarvis"). This is real,
    working code, but it is not a low-power/offline wake-word model —
    say so plainly in the README rather than overclaim "wake word".
  - Listening is only ever started by an explicit call (start_listening)
    and can be stopped at any time (stop_listening) — "continuous
    listening mode with user-controlled activation", per the spec.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Callable, Optional


@dataclass
class VoiceConfig:
    wake_word: str = "hey jarvis"
    language: str = "en-IN"  # supports Hindi via "hi-IN"


class VoiceInterface:
    def __init__(self, config: VoiceConfig, on_command: Callable[[str], None]):
        self.config = config
        self.on_command = on_command
        self._listening = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._awake = False

    @staticmethod
    def available() -> tuple[bool, Optional[str]]:
        try:
            import speech_recognition  # noqa: F401
            import pyttsx3  # noqa: F401
        except ImportError as exc:
            return False, (
                f"voice dependencies not available ({exc}). Install SpeechRecognition, "
                "PyAudio and pyttsx3, and run on a machine with a microphone/speakers."
            )
        return True, None

    def speak(self, text: str) -> None:
        ok, reason = self.available()
        if not ok:
            raise RuntimeError(reason)
        import pyttsx3

        engine = pyttsx3.init()
        engine.say(text)
        engine.runAndWait()

    def start_listening(self) -> None:
        ok, reason = self.available()
        if not ok:
            raise RuntimeError(reason)
        if self._thread and self._thread.is_alive():
            return  # already running
        self._listening.set()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop_listening(self) -> None:
        self._listening.clear()

    def is_listening(self) -> bool:
        return self._listening.is_set()

    def _loop(self) -> None:
        import speech_recognition as sr

        recognizer = sr.Recognizer()
        mic = sr.Microphone()
        with mic as source:
            recognizer.adjust_for_ambient_noise(source, duration=0.5)

        while self._listening.is_set():
            try:
                with mic as source:
                    audio = recognizer.listen(source, timeout=5, phrase_time_limit=8)
                text = recognizer.recognize_google(audio, language=self.config.language).strip()
            except sr.WaitTimeoutError:
                continue
            except sr.UnknownValueError:
                continue
            except Exception:
                # Any transient STT/network error: back off and keep listening
                # rather than crashing the voice loop (requirement #16).
                continue

            lower = text.lower()
            if not self._awake:
                if self.config.wake_word in lower:
                    self._awake = True
                    remainder = lower.split(self.config.wake_word, 1)[1].strip()
                    if remainder:
                        self.on_command(remainder)
                        self._awake = False
                continue
            else:
                self.on_command(text)
                self._awake = False
