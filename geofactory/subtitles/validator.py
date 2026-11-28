"""Offline parsers and invariant validators for SRT and WebVTT."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .generator import MAX_CHARS_PER_LINE, MAX_LINES_PER_CUE, MIN_CUE_SECONDS, MAX_CUE_SECONDS


@dataclass(frozen=True)
class ParsedCue:
    start_s: float
    end_s: float
    text: str


def _parse_timestamp(value: str) -> float:
    value = value.strip().replace(",", ".")
    parts = value.split(":")
    if len(parts) != 3:
        raise ValueError("invalid subtitle timestamp")
    hours, minutes, seconds = parts
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _parse(content: str, webvtt: bool) -> list[ParsedCue]:
    content = content.replace("\r\n", "\n").strip()
    if webvtt:
        if not content.startswith("WEBVTT"):
            raise ValueError("VTT must start with WEBVTT")
        content = content.split("\n", 1)[1].strip() if "\n" in content else ""
    blocks = [b.strip() for b in re.split(r"\n\s*\n", content) if b.strip()]
    cues: list[ParsedCue] = []
    for block in blocks:
        lines = block.splitlines()
        if not webvtt:
            if not lines or not lines[0].strip().isdigit():
                raise ValueError("SRT cue must begin with an integer")
            lines = lines[1:]
        if len(lines) < 2:
            raise ValueError("subtitle cue missing timing and text")
        timing = lines[0]
        match = re.fullmatch(r"\s*(\S+)\s*-->\s*(\S+)\s*", timing)
        if not match:
            raise ValueError("invalid subtitle timing line")
        start = _parse_timestamp(match.group(1))
        end = _parse_timestamp(match.group(2))
        text = "\n".join(lines[1:]).strip()
        cues.append(ParsedCue(start, end, text))
    return cues


def validate_cues(cues: list[ParsedCue]) -> list[str]:
    errors: list[str] = []
    previous_end = -1.0
    for i, cue in enumerate(cues):
        if cue.start_s < 0:
            errors.append(f"cue {i}: negative start")
        if cue.end_s < cue.start_s:
            errors.append(f"cue {i}: end before start")
        duration = cue.end_s - cue.start_s
        if duration < MIN_CUE_SECONDS - 1e-6:
            errors.append(f"cue {i}: duration below {MIN_CUE_SECONDS}s")
        if duration > MAX_CUE_SECONDS + 1e-6:
            errors.append(f"cue {i}: duration above {MAX_CUE_SECONDS}s")
        if cue.start_s < previous_end - 1e-6:
            errors.append(f"cue {i}: overlaps previous cue")
        lines = cue.text.splitlines()
        if len(lines) > MAX_LINES_PER_CUE:
            errors.append(f"cue {i}: more than {MAX_LINES_PER_CUE} lines")
        if any(len(line) > MAX_CHARS_PER_LINE for line in lines):
            errors.append(f"cue {i}: line exceeds {MAX_CHARS_PER_LINE} chars")
        previous_end = cue.end_s
    return errors


def validate_srt(content: str) -> list[str]:
    try:
        return validate_cues(_parse(content, False))
    except (ValueError, OverflowError) as exc:
        return [str(exc)]


def validate_vtt(content: str) -> list[str]:
    try:
        return validate_cues(_parse(content, True))
    except (ValueError, OverflowError) as exc:
        return [str(exc)]
