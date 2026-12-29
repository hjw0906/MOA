"""Modular offline-first Voice Engine (TTS + STT) independent of text mode."""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Optional


@dataclass
class VoiceSettings:
    enabled: bool = False
    tts_enabled: bool = True
    stt_enabled: bool = True
    wake_word_enabled: bool = False
    speech_rate: int = 185
    language: str = "ko-KR"


class VoiceEngine:
    def __init__(self, settings: Optional[VoiceSettings] = None) -> None:
        self.settings = settings or VoiceSettings()
        self._tts_lock = threading.Lock()

    def set_enabled(self, enabled: bool) -> None:
        self.settings.enabled = enabled

    def is_tts_available(self) -> bool:
        try:
            import pyttsx3  # type: ignore  # noqa: F401
            return True
        except Exception:
            return False

    def is_stt_available(self) -> bool:
        try:
            import speech_recognition  # type: ignore  # noqa: F401
            return True
        except Exception:
            return False

    def speak_async(self, text: str) -> bool:
        if not (self.settings.enabled and self.settings.tts_enabled) or not text.strip():
            return False
        if not self.is_tts_available():
            return False

        def _worker():
            with self._tts_lock:
                try:
                    import pyttsx3  # type: ignore
                    engine = pyttsx3.init()
                    engine.setProperty("rate", self.settings.speech_rate)
                    engine.say(text[:500])
                    engine.runAndWait()
                except Exception:
                    pass

        threading.Thread(target=_worker, daemon=True).start()
        return True

    def listen_once(self, timeout: float = 5.0) -> Optional[str]:
        if not (self.settings.enabled and self.settings.stt_enabled):
            return None
        try:
            import speech_recognition as sr  # type: ignore
            recognizer = sr.Recognizer()
            with sr.Microphone() as source:
                recognizer.adjust_for_ambient_noise(source, duration=0.4)
                audio = recognizer.listen(source, timeout=timeout, phrase_time_limit=12)
            if hasattr(recognizer, "recognize_whisper"):
                return str(recognizer.recognize_whisper(audio, language="korean"))
            return str(recognizer.recognize_google(audio, language=self.settings.language))
        except Exception:
            return None
