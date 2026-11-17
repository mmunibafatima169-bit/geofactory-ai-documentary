# Timeline Module

Word-level narration timing and cue synchronization for documentary production.

## Overview

The `geofactory.timeline` module provides tools to:
- Load word-level timestamps from TTS output (JSON)
- Estimate word timings from plain text when TTS timestamps unavailable
- Resolve production cues (map zooms, visual changes, lower-thirds) to absolute timestamps
- Build a complete scene timeline with no gaps/overlaps

## Data Models

### WordTiming
```python
@dataclass(frozen=True)
class WordTiming:
    word: str           # The word text
    start_s: float      # Start time in seconds (>= 0)
    end_s: float        # End time in seconds (>= start_s)
```

### Cue
```python
@dataclass(frozen=True)
class Cue:
    id: str                    # Unique identifier
    kind: str                  # "map_zoom", "visual_change", "lower_third", etc.
    anchor_text: str           # Phrase to find in narration (case-insensitive, punctuation ignored)
    offset_s: float = 0.0      # Seconds relative to anchor word start
    duration_s: float = 0.0    # Cue duration
    payload: dict = {}         # Additional data for the cue
    occurrence: int = 1        # Which occurrence of anchor_text (1-based)
```

### TimelineScene
```python
@dataclass(frozen=True)
class TimelineScene:
    scene_id: str
    start_s: float
    end_s: float
    cues: tuple[Cue, ...]
    words: tuple[WordTiming, ...]
```

## Word Timing JSON Format

```json
[
  {"word": "Hello", "start": 0.0, "end": 0.5},
  {"word": "world", "start": 0.5, "end": 1.0}
]
```

Validation rules:
- `start >= 0`
- `end >= start`
- Monotonic non-decreasing: each word's start >= previous word's end

## API

### load_word_timings(path)
Load and validate word timings from JSON file.

### estimate_word_timings(text, total_duration_s)
Estimate word timings from plain text. Distributes duration proportionally by character count with pause weights for punctuation (.,?!;:).

### resolve_cue(cue, words) -> CueResolution
Find anchor_text in word list (case-insensitive, punctuation ignored), return absolute timestamp.
Raises `ValueError` if anchor not found or occurrence out of range.

### build_timeline(scene_plans, total_duration_s, word_timings=None) -> list[TimelineScene]
Build complete timeline from scene plans. Each plan has narration_text and cues.
- Divides words proportionally to narration length
- Ensures no gaps/overlaps between scenes
- Last scene ends exactly at total_duration_s
- Enforces minimum scene duration (default 2.5s)

## Example Usage

```python
from geofactory.timeline import (
    estimate_word_timings, Cue, ScenePlan, build_timeline
)

# Narration text
narration = "Singapore is a city state. It was founded in 1819."

# Estimate timings for 30 second documentary
words = estimate_word_timings(narration, 30.0)

# Define scenes with cues
plans = [
    ScenePlan("intro", "Singapore is a city state", [
        Cue("map_zoom_sg", "map_zoom", "Singapore"),
    ]),
    ScenePlan("history", "It was founded in 1819", [
        Cue("lower_third_1819", "lower_third", "1819"),
    ]),
]

# Build timeline
scenes = build_timeline(plans, 30.0)

for scene in scenes:
    print(f"{scene.scene_id}: {scene.start_s:.1f}s - {scene.end_s:.1f}s")
    for cue in scene.cues:
        print(f"  Cue: {cue.kind} at '{cue.anchor_text}'")
```

## Cue Resolution Details

- **Matching**: Case-insensitive, punctuation ignored (`"Hello!"` matches `"hello"`)
- **Multi-word anchors**: `"founded in"` matches consecutive words
- **Occurrences**: `occurrence=2` finds second match
- **Offsets**: `offset_s=0.5` triggers 0.5s after anchor word starts
- **Warnings**: Negative times, out-of-bounds cues generate warnings but don't fail

## Error Handling

All validation errors raise `ValueError` with descriptive messages:
- Invalid word timing data
- Anchor text not found
- Occurrence out of range
- Scene gaps/overlaps
- Minimum duration violations
- Total duration mismatch
