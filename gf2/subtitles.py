"""Sentence-aware subtitle cues synced to per-scene narration audio."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

from .models import DocumentaryPlan

MAX_LINE = 42
MAX_CUE_CHARS = 84
MIN_CUE_S = 1.2


class SubtitleError(ValueError):
    """Subtitles cannot be built from the given plan/timing."""


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str


def split_sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", " ".join(text.split())) if s]


def _pieces(sentence: str) -> list[str]:
    if len(sentence) <= MAX_CUE_CHARS:
        return [sentence]
    n = math.ceil(len(sentence) / MAX_CUE_CHARS)
    target = len(sentence) / n
    out: list[str] = []
    cur = ""
    for word in sentence.split():
        nxt = f"{cur} {word}" if cur else word
        if cur and len(nxt) > target:
            out.append(cur)
            cur = word
        else:
            cur = nxt
    if cur:
        out.append(cur)
    return out


def wrap_lines(text: str) -> str:
    """Break into at most two balanced lines."""
    if len(text) <= MAX_LINE:
        return text
    best = None
    for i, ch in enumerate(text):
        if ch == " ":
            a, b = text[:i], text[i + 1:]
            score = max(len(a), len(b))
            if best is None or score < best[0]:
                best = (score, a, b)
    if best is None:
        return text
    return best[1] + "\n" + best[2]


def _merge_short(items: list[str], audio_s: float) -> list[str]:
    items = list(items)
    while len(items) > 1:
        total = sum(len(t) for t in items)
        durs = [audio_s * len(t) / total for t in items]
        merged = False
        for i in sorted(range(len(items)), key=lambda k: durs[k]):
            if durs[i] >= MIN_CUE_S:
                break
            options = [
                j for j in (i - 1, i + 1)
                if 0 <= j < len(items)
                and len(items[i]) + len(items[j]) + 1 <= MAX_CUE_CHARS
            ]
            if not options:
                continue
            j = min(options, key=lambda k: durs[k])
            lo, hi = sorted((i, j))
            items[lo:hi + 1] = [items[lo] + " " + items[hi]]
            merged = True
            break
        if not merged:
            break
    return items


def build_cues(plan: DocumentaryPlan, scene_audio_s: dict[str, float]) -> list[Cue]:
    """Cues inside each scene's audio window; scene starts follow the timed visuals."""
    cues: list[Cue] = []
    scene_start = 0.0
    for sc in plan.scenes:
        audio = scene_audio_s.get(sc.id)
        if audio is None or audio <= 0:
            raise SubtitleError(f"scene {sc.id}: no audio length")
        pieces = [p for s in split_sentences(sc.narration) for p in _pieces(s)]
        if pieces:
            pieces = _merge_short(pieces, audio)
            total = sum(len(p) for p in pieces)
            pos = scene_start
            for p in pieces:
                d = audio * len(p) / total
                cues.append(Cue(pos, pos + d, wrap_lines(p)))
                pos += d
        scene_start += sc.visual_seconds
    return cues


def _srt_ts(t: float) -> str:
    ms = round(t * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _ass_ts(t: float) -> str:
    cs = round(t * 100)
    h, cs = divmod(cs, 360_000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def write_srt(path: Path, cues: list[Cue]) -> None:
    blocks = []
    for i, c in enumerate(cues, 1):
        blocks.append(f"{i}\n{_srt_ts(c.start)} --> {_srt_ts(c.end)}\n{c.text}\n")
    Path(path).write_text("\n".join(blocks), encoding="utf-8")


def write_ass(path: Path, cues: list[Cue], width: int, height: int) -> None:
    fs = round(height * 0.045)
    outline = max(1, round(height * 0.0025))
    margin_v = round(height * 0.07)
    margin_x = round(width * 0.08)
    head = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {width}\nPlayResY: {height}\n"
        "WrapStyle: 2\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
        "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,DejaVu Sans,{fs},&H00FFFFFF,&H000000FF,&H00000000,"
        f"&H80000000,-1,0,0,0,100,100,0,0,1,{outline},0,2,"
        f"{margin_x},{margin_x},{margin_v},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, "
        "Effect, Text\n"
    )
    lines = []
    for c in cues:
        text = c.text.replace("{", "(").replace("}", ")").replace("\n", "\\N")
        lines.append(
            f"Dialogue: 0,{_ass_ts(c.start)},{_ass_ts(c.end)},Default,,0,0,0,,{text}"
        )
    Path(path).write_text(head + "\n".join(lines) + "\n", encoding="utf-8")
