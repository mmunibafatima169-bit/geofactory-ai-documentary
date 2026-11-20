"""Timeline module for word-level narration timing and cue synchronization."""

from geofactory.timeline.models import WordTiming, Cue, TimelineScene
from geofactory.timeline.word_timing import load_word_timings, estimate_word_timings
from geofactory.timeline.cues import resolve_cue
from geofactory.timeline.builder import build_timeline
from geofactory.timeline.remotion_props import (
    export_remotion_props,
    validate_remotion_props,
    seconds_to_frames,
)

__all__ = [
    "WordTiming",
    "Cue",
    "TimelineScene",
    "load_word_timings",
    "estimate_word_timings",
    "resolve_cue",
    "build_timeline",
]
