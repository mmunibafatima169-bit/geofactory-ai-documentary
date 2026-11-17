"""Data models for timeline and cue synchronization."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(frozen=True)
class WordTiming:
    """A single word with its start and end timestamps in seconds."""
    word: str
    start_s: float
    end_s: float

    def __post_init__(self) -> None:
        if self.start_s < 0:
            raise ValueError(f"start_s must be >= 0, got {self.start_s}")
        if self.end_s < self.start_s:
            raise ValueError(f"end_s ({self.end_s}) must be >= start_s ({self.start_s})")


@dataclass(frozen=True)
class Cue:
    """A production cue anchored to narration."""
    id: str
    kind: str  # e.g., "map_zoom", "visual_change", "lower_third"
    anchor_text: str  # phrase to find in narration (case-insensitive, punctuation ignored)
    offset_s: float = 0.0  # seconds relative to anchor word start
    duration_s: float = 0.0
    payload: dict[str, Any] = field(default_factory=dict)
    occurrence: int = 1  # 1-based: which occurrence of anchor_text to use


@dataclass(frozen=True)
class TimelineScene:
    """A scene in the documentary timeline with its cues and word range."""
    scene_id: str
    start_s: float
    end_s: float
    cues: tuple[Cue, ...]
    words: tuple[WordTiming, ...]

    def __post_init__(self) -> None:
        if self.start_s < 0:
            raise ValueError(f"start_s must be >= 0, got {self.start_s}")
        if self.end_s <= self.start_s:
            raise ValueError(f"end_s ({self.end_s}) must be > start_s ({self.start_s})")
        if self.words:
            first = self.words[0].start_s
            last = self.words[-1].end_s
            if abs(first - self.start_s) > 0.1:
                raise ValueError(f"Scene start_s {self.start_s} doesn't match first word start {first}")
            if abs(last - self.end_s) > 0.1:
                raise ValueError(f"Scene end_s {self.end_s} doesn't match last word end {last}")


@dataclass
class CueResolution:
    """Result of resolving a cue to absolute time."""
    cue: Cue
    absolute_time_s: float
    matched_word_index: int
    matched_word: str
    warnings: list[str] = field(default_factory=list)

    @property
    def clamped_time_s(self) -> float:
        """Absolute time clamped to non-negative."""
        return max(0.0, self.absolute_time_s)
