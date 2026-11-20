"""SRT and WebVTT export for word-level timeline timings."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Sequence

from geofactory.timeline.models import WordTiming

MAX_CHARS_PER_LINE = 42
MAX_LINES_PER_CUE = 2
MIN_CUE_SECONDS = 1.0
MAX_CUE_SECONDS = 6.0


@dataclass(frozen=True)
class CueText:
    start_s: float
    end_s: float
    text: str


def _timestamp(seconds: float, separator: str) -> str:
    if seconds < 0:
        raise ValueError("subtitle timestamps cannot be negative")
    millis = int(round(seconds * 1000))
    h, rem = divmod(millis, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{separator}{ms:03d}"


def _join_words(words: Sequence[str]) -> str:
    return " ".join(w.strip() for w in words if w.strip())


def _split_by_width(text: str) -> list[str]:
    lines: list[str] = []
    for paragraph in text.splitlines() or [text]:
        remaining = paragraph.strip()
        if not remaining:
            continue
        if len(remaining) <= MAX_CHARS_PER_LINE:
            lines.append(remaining)
            continue
        while remaining:
            if len(remaining) <= MAX_CHARS_PER_LINE:
                lines.append(remaining)
                break
            cut = remaining.rfind(" ", 0, MAX_CHARS_PER_LINE + 1)
            if cut <= 0:
                cut = MAX_CHARS_PER_LINE
            lines.append(remaining[:cut].strip())
            remaining = remaining[cut:].strip()
    return lines[:MAX_LINES_PER_CUE]


def _sentence_break(word: str) -> bool:
    return bool(re.search(r"[.!?;:](['\"\)\]]*)$", word))


def build_cues(word_timings: Iterable[WordTiming]) -> list[CueText]:
    """Pack word timings into balanced, bounded, word-boundary cues."""
    words = list(word_timings)
    if not words:
        return []
    for i, timing in enumerate(words):
        if timing.start_s < 0 or timing.end_s < timing.start_s:
            raise ValueError(f"invalid word timing at index {i}")
        if i and timing.start_s < words[i - 1].end_s - 1e-9:
            raise ValueError("word timings overlap or are not monotonic")

    n = len(words)
    inf = float("inf")
    costs = [inf] * (n + 1)
    previous = [-1] * (n + 1)
    costs[0] = 0.0
    total_duration = words[-1].end_s - words[0].start_s
    # A whole-text duration under the minimum is infeasible when it has no
    # neighbouring cue from which it could extend.  Leave it untouched and let
    # validate_srt report the invariant explicitly.
    if n == 1 and words[0].end_s - words[0].start_s > MAX_CUE_SECONDS + 1e-6:
        return [CueText(words[0].start_s, words[0].end_s, words[0].word)]

    # Dynamic partition over word boundaries.  Hard violations dominate,
    # punctuation strongly prefers sentence boundaries, and balance is used
    # when cue durations are otherwise comparable.
    for i in range(n):
        if costs[i] == inf:
            continue
        start = words[i].start_s
        for j in range(i + 1, n + 1):
            end = words[j - 1].end_s
            duration = end - start
            if duration > MAX_CUE_SECONDS + 1e-6:
                break
            if duration < MIN_CUE_SECONDS - 1e-6:
                continue
            punctuation = 10.0 if j < n and _sentence_break(words[j - 1].word) else 0.0
            balance = abs(duration - 3.5)
            candidate = costs[i] + balance - punctuation
            if candidate < costs[j] - 1e-12:
                costs[j] = candidate
                previous[j] = i

    if costs[n] == inf:
        # Whole text/pauses can be infeasible.  Keep the cue end at a real word
        # end only for the single/short total exported cue; validate_srt then
        # reports the invariant explicitly.  This does not loosen normal limits.
        if words[-1].end_s - words[0].start_s < MIN_CUE_SECONDS:
            return [CueText(words[0].start_s, words[-1].end_s,
                            _join_words([w.word for w in words]))]
        raise ValueError("subtitle text has no valid partition within 1.0--6.0 seconds")

    boundaries: list[int] = []
    j = n
    while j:
        i = previous[j]
        if i < 0:
            raise AssertionError("subtitle partition reconstruction failed")
        boundaries.append(j)
        j = i
    boundaries.reverse()

    cues: list[CueText] = []
    i = 0
    for j in boundaries:
        cues.append(CueText(
            words[i].start_s,
            words[j - 1].end_s,
            _join_words([w.word for w in words[i:j]]),
        ))
        i = j

    # A short unavoidable tail may borrow end time forward, never start time:
    # seed 42's 0.851 s tail is feasible and gets shifted backward instead.
    if len(cues) >= 2:
        for k in range(len(cues) - 1, 0, -1):
            tail = cues[k]
            if tail.end_s - tail.start_s < MIN_CUE_SECONDS - 1e-6:
                prior = cues[k - 1]
                tail_start = tail.end_s - MIN_CUE_SECONDS
                if tail_start >= prior.start_s and tail_start >= prior.end_s - 1e-9:
                    word_index = k
                    cues[k - 1] = CueText(prior.start_s, tail_start, prior.text)
                    cues[k] = CueText(tail_start, tail.end_s, tail.text)
    return cues


def export_srt(word_timings: Iterable[WordTiming]) -> str:
    cues = build_cues(word_timings)
    blocks = []
    for i, cue in enumerate(cues, 1):
        lines = _split_by_width(cue.text)
        blocks.append(f"{i}\n{_timestamp(cue.start_s, ',')} --> {_timestamp(cue.end_s, ',')}\n" + "\n".join(lines))
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def export_vtt(word_timings: Iterable[WordTiming]) -> str:
    cues = build_cues(word_timings)
    blocks = ["WEBVTT"]
    for cue in cues:
        lines = _split_by_width(cue.text)
        blocks.append(f"{_timestamp(cue.start_s, '.')} --> {_timestamp(cue.end_s, '.')}\n" + "\n".join(lines))
    return "\n\n".join(blocks) + ("\n" if blocks else "")
