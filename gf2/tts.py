"""Text-to-speech engines. Missing models/tools raise; nothing falls back silently."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Protocol

from .deps import MissingDependency, require_tools


class TTSError(RuntimeError):
    """Speech synthesis failed."""


class TTSEngine(Protocol):
    name: str

    def synthesize(self, text: str, out: Path) -> None: ...


class EspeakEngine:
    """Robotic but dependency-light. For tests and CI only, not for final videos."""

    name = "espeak-ng"

    def __init__(self, voice: str = "en-us", wpm: int = 150) -> None:
        self.voice = voice
        self.wpm = wpm

    def synthesize(self, text: str, out: Path) -> None:
        require_tools("espeak-ng")
        proc = subprocess.run(
            ["espeak-ng", "-v", self.voice, "-s", str(self.wpm),
             "-w", str(out), "--stdin"],
            input=text, text=True, capture_output=True, timeout=120,
        )
        if proc.returncode != 0:
            raise TTSError(f"espeak-ng failed: {proc.stderr.strip()[:200]}")


class KokoroEngine:
    """Local neural TTS via kokoro-onnx. Needs model + voices files on disk."""

    def __init__(
        self,
        model_path: str | None = None,
        voices_path: str | None = None,
        voice: str = "af_heart",
        speed: float = 1.0,
        lang: str = "en-us",
    ) -> None:
        self.model_path = model_path or os.environ.get("GF2_KOKORO_MODEL", "")
        self.voices_path = voices_path or os.environ.get("GF2_KOKORO_VOICES", "")
        self.voice = voice
        self.speed = speed
        self.lang = lang
        self.name = f"kokoro:{voice}"
        self._engine = None

    def _load(self):
        if self._engine is not None:
            return self._engine
        for label, p in (("model", self.model_path), ("voices", self.voices_path)):
            if not p or not Path(p).is_file():
                raise TTSError(f"kokoro {label} file not found: {p!r}")
        try:
            from kokoro_onnx import Kokoro
        except ImportError as exc:
            raise MissingDependency("pip package kokoro-onnx is not installed") from exc
        self._engine = Kokoro(self.model_path, self.voices_path)
        return self._engine

    def synthesize(self, text: str, out: Path) -> None:
        engine = self._load()
        try:
            import soundfile as sf
        except ImportError as exc:
            raise MissingDependency("pip package soundfile is not installed") from exc
        samples, rate = engine.create(
            text, voice=self.voice, speed=self.speed, lang=self.lang
        )
        sf.write(str(out), samples, rate, subtype="PCM_16")
