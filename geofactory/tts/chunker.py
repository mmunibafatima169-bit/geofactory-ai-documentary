"""Deterministic, offline TTS sentence chunking.

This module is intentionally independent of media production adapters.
No speech output or licence/voice status is inferred here.
"""

from __future__ import annotations

import re

MAX_CHARS = 400

# Common abbreviations that contain terminal punctuation but do not end a
# narration sentence.  Decimal and time suffixes are handled structurally.
ABBREVIATIONS = (
    "dr.",
    "st.",
    "u.s.",
    "u.k.",
    "e.g.",
    "i.e.",
    "vs.",
    "a.m.",
    "p.m.",
    "mr.",
    "mrs.",
    "ms.",
    "prof.",
)

_YEAR_OR_NUMBER = re.compile(r"\b\d+(?:[.,]\d+)*\b")


def _sentence_spans(text: str) -> list[tuple[int, int]]:
    """Return sentence spans without splitting abbreviations or numbers."""
    if not text:
        return []
    spans: list[tuple[int, int]] = []
    start = 0
    i = 0
    length = len(text)
    while i < length:
        char = text[i]
        if char not in ".!?":
            i += 1
            continue

        # Never treat punctuation inside a number or decimal as a sentence end.
        if char == "." and i > 0 and i + 1 < length:
            left = text[i - 1].isdigit()
            right = text[i + 1].isdigit()
            if left or right:
                i += 1
                continue

        before = text[max(0, i - 8):i + 1].lower()
        abbreviation = any(before.endswith(abbrev) for abbrev in ABBREVIATIONS)
        matched = next((abbrev for abbrev in ABBREVIATIONS if before.endswith(abbrev)), "")
        # Title/name abbreviations are not sentence ends when followed by a
        # capitalized name or place.
        if char == "." and i + 1 < length and text[i + 1].isspace() and i + 2 < length:
            if text[i + 2].isupper() and matched in ("dr.", "st.", "mr.", "mrs.", "ms.", "prof."):
                abbreviation = True
        if char == ".":
            before = text[max(0, i - 3):i + 1].lower()
            if before in ("a.m.", "p.m.") or before.endswith(" a.m.") or before.endswith(" p.m."):
                abbreviation = True
                if i + 1 < length and text[i + 1].isspace() and i + 2 < length:
                    if text[i + 2].isupper():
                        abbreviation = False
        if abbreviation:
            i += 1
            continue

        if i + 1 < length and text[i + 1].isalnum():
            i += 1
            continue

        spans.append((start, i + 1))
        j = i + 1
        while j < length and text[j].isspace():
            j += 1
        start = j
        i = j
    if start < length:
        if text[start:].strip():
            spans.append((start, length))
    return spans


def split_sentences(text: str) -> list[str]:
    """Split text on sentence boundaries while preserving original whitespace."""
    return [text[a:b].strip() for a, b in _sentence_spans(text) if text[a:b].strip()]


def chunk_text(text: str, max_chars: int = MAX_CHARS) -> list[str]:
    """Chunk script text by sentences, then commas for overlong sentences."""
    if max_chars < 1:
        raise ValueError("max_chars must be positive")
    sentences = split_sentences(text)
    if not sentences:
        return []

    chunks: list[str] = []
    current = ""

    for sentence in sentences:
        candidate = f"{current} {sentence}".strip()
        if len(candidate) <= max_chars:
            current = candidate
            continue
        if current:
            chunks.append(current)
            current = ""

        if len(sentence) <= max_chars:
            current = sentence
            continue

        # Break a single sentence only at comma/semicolon boundaries.
        parts = re.split(r"(?<=[,;])\s+", sentence)
        pending = ""
        for part in parts:
            candidate = f"{pending} {part}".strip()
            if len(candidate) <= max_chars:
                pending = candidate
            else:
                if pending:
                    chunks.append(pending)
                if len(part) <= max_chars:
                    pending = part
                else:
                    # Preserve a long unbroken word or number rather than inventing words.
                    for word in re.findall(r"\S+", part):
                        candidate = f"{pending} {word}".strip()
                        if len(candidate) <= max_chars:
                            pending = candidate
                        else:
                            if pending:
                                chunks.append(pending)
                            pending = word
        if pending:
            chunks.append(pending)
    if current:
        chunks.append(current)
    return chunks


def chunk_round_trip_text(chunks: list[str]) -> str:
    """Join chunks with one space for deterministic round-trip comparison."""
    return " ".join(chunks)
