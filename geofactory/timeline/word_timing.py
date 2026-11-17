"""Word timing loading and estimation."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from geofactory.timeline.models import WordTiming


# Punctuation that adds pause weight
PAUSE_PUNCTUATION = {'.', ',', '?', '!', ';', ':'}
PAUSE_WEIGHTS = {
    '.': 2.0,
    '?': 2.0,
    '!': 2.0,
    ';': 1.5,
    ':': 1.5,
    ',': 1.2,
}


def _normalize_text_for_matching(text: str) -> str:
    """Normalize text for case-insensitive, punctuation-ignored matching."""
    return re.sub(r'[^\w\s]', '', text.lower().strip())


def load_word_timings(path: Path | str) -> list[WordTiming]:
    """Load word timings from a JSON file.

    Expected format: list of {"word": str, "start": float, "end": float}

    Args:
        path: Path to JSON file.

    Returns:
        List of WordTiming objects.

    Raises:
        ValueError: If validation fails (non-monotonic, negative, etc.)
        FileNotFoundError: If file doesn't exist.
        json.JSONDecodeError: If JSON is invalid.
    """
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))

    if not isinstance(data, list):
        raise ValueError("Word timings JSON must be a list")

    timings: list[WordTiming] = []
    prev_end = 0.0

    for i, item in enumerate(data):
        if not isinstance(item, dict):
            raise ValueError(f"Item {i} must be an object")

        word = item.get("word")
        start = item.get("start")
        end = item.get("end")

        if not isinstance(word, str) or not word:
            raise ValueError(f"Item {i}: 'word' must be a non-empty string")
        if not isinstance(start, (int, float)):
            raise ValueError(f"Item {i}: 'start' must be a number")
        if not isinstance(end, (int, float)):
            raise ValueError(f"Item {i}: 'end' must be a number")

        # Use same error message format as WordTiming.__post_init__ for test compatibility
        if start < 0:
            raise ValueError(f"start_s must be >= 0, got {start}")
        if end < start:
            raise ValueError(f"end_s ({end}) must be >= start_s ({start})")
        if start < prev_end - 1e-9:  # allow tiny floating point tolerance
            raise ValueError(
                f"start ({start}) must be >= previous end ({prev_end})"
            )

        timings.append(WordTiming(word=word, start_s=float(start), end_s=float(end)))
        prev_end = float(end)

    return timings


def estimate_word_timings(text: str, total_duration_s: float) -> list[WordTiming]:
    """Estimate word timings from plain text when TTS timestamps unavailable.

    Distributes total_duration_s proportionally by character length of each word,
    with extra pause weight for punctuation.

    Args:
        text: Narration text.
        total_duration_s: Total duration in seconds (must be > 0).

    Returns:
        List of WordTiming objects spanning exactly total_duration_s.
    """
    if total_duration_s <= 0:
        raise ValueError(f"total_duration_s must be > 0, got {total_duration_s}")

    # Split into words, keeping punctuation attached
    # Pattern: word characters + optional trailing punctuation
    tokens = re.findall(r'\S+', text)
    if not tokens:
        return []

    # Calculate weights for each token
    weights: list[float] = []
    words: list[str] = []

    for token in tokens:
        # Strip trailing punctuation for the word, but check for pause
        word = token.rstrip('.,?!;:')
        punct = token[len(word):] if len(token) > len(word) else ''

        # Base weight = character count of word
        weight = max(1.0, float(len(word)))

        # Add pause weight for trailing punctuation
        for p in punct:
            weight += PAUSE_WEIGHTS.get(p, 0.0)

        weights.append(weight)
        words.append(word)

    total_weight = sum(weights)
    if total_weight <= 0:
        # Fallback: equal distribution
        weights = [1.0] * len(words)
        total_weight = float(len(words))

    # Distribute time proportionally
    timings: list[WordTiming] = []
    current_time = 0.0

    for i, (word, weight) in enumerate(zip(words, weights)):
        duration = (weight / total_weight) * total_duration_s
        start = current_time
        end = start + duration

        # Ensure last word ends exactly at total_duration_s
        if i == len(words) - 1:
            end = total_duration_s

        # Guard against floating point issues
        if end < start:
            end = start

        timings.append(WordTiming(word=word, start_s=start, end_s=end))
        current_time = end

    return timings


def save_word_timings(timings: list[WordTiming], path: Path | str) -> None:
    """Save word timings to JSON file."""
    path = Path(path)
    data = [
        {"word": w.word, "start": w.start_s, "end": w.end_s}
        for w in timings
    ]
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
