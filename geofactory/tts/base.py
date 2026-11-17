"""Abstract base class for TTS engines."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from geofactory.timeline.models import WordTiming


@dataclass
class TTSResult:
    """Result of TTS synthesis."""
    wav_path: Path
    duration_s: float
    word_timings: list[WordTiming] | None
    engine: str
    voice: str | None
    licence_note: str
    timings_estimated: bool = False


class TTSEngine(ABC):
    """Abstract base class for TTS engines."""
    
    @property
    @abstractmethod
    def name(self) -> str:
        """Engine name (e.g., 'silent-test', 'kokoro')."""
        pass
    
    @property
    @abstractmethod
    def available_voices(self) -> list[str]:
        """List of available voice identifiers."""
        pass
    
    @abstractmethod
    def synthesize(
        self,
        text: str,
        out_wav: Path,
        voice: str | None = None,
        **kwargs: Any,
    ) -> TTSResult:
        """Synthesize text to speech.
        
        Args:
            text: Text to synthesize.
            out_wav: Output WAV file path.
            voice: Voice identifier (engine-specific).
            **kwargs: Engine-specific options.
            
        Returns:
            TTSResult with audio file path, duration, word timings, and metadata.
        """
        pass
    
    def check_available(self) -> bool:
        """Check if engine is available (dependencies installed, etc.)."""
        return True


# Registry for engine factories
_ENGINE_FACTORIES: dict[str, type[TTSEngine]] = {}


def register_engine(name: str, engine_class: type[TTSEngine]) -> None:
    """Register a TTS engine class."""
    _ENGINE_FACTORIES[name] = engine_class


def get_engine(name: str) -> TTSEngine:
    """Get TTS engine instance by name.
    
    Args:
        name: Engine name (e.g., 'silent-test', 'kokoro').
        
    Returns:
        Engine instance.
        
    Raises:
        ValueError: If engine name is unknown.
    """
    if name not in _ENGINE_FACTORIES:
        available = ", ".join(sorted(_ENGINE_FACTORIES.keys()))
        raise ValueError(f"Unknown TTS engine: {name}. Available: {available}")
    return _ENGINE_FACTORIES[name]()
