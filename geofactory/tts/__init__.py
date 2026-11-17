"""TTS (Text-to-Speech) engine interface and adapters."""

from __future__ import annotations

from geofactory.tts.base import TTSEngine, TTSResult, get_engine, register_engine
from geofactory.tts.silent_adapter import SilentTTSEngine
from geofactory.tts.kokoro_adapter import KokoroTTSEngine

__all__ = [
    "TTSEngine",
    "TTSResult",
    "SilentTTSEngine",
    "KokoroTTSEngine",
    "get_engine",
    "register_engine",
]
