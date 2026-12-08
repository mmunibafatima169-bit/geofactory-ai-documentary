"""Narrate every scene, measure real audio length, and time visuals to it."""
from __future__ import annotations

import os
import re
import wave
from pathlib import Path

from .models import DocumentaryPlan
from .store import ProjectStore
from .timing import apply_timing
from .tts import TTSEngine, TTSError

SAFE_ID = re.compile(r"^[A-Za-z0-9_-]+$")
DEFAULT_PAUSE_S = 0.4


def wav_info(path: Path) -> tuple[int, int, int, int]:
    """Return (channels, sample_width_bytes, sample_rate, frames)."""
    try:
        with wave.open(str(path), "rb") as w:
            return w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
    except (wave.Error, EOFError) as exc:
        raise TTSError(f"{path.name} is not a valid wav: {exc}") from exc


def narrate_plan(
    store: ProjectStore,
    plan: DocumentaryPlan,
    engine: TTSEngine,
    pause: float = DEFAULT_PAUSE_S,
) -> DocumentaryPlan:
    plan.ensure_valid()
    for sc in plan.scenes:
        if not SAFE_ID.match(sc.id):
            raise TTSError(f"unsafe scene id for a filename: {sc.id!r}")

    durations: dict[str, float] = {}
    paths: list[Path] = []
    params: tuple[int, int, int] | None = None
    for sc in plan.scenes:
        out = store.path("audio", f"{sc.id}.wav")
        engine.synthesize(sc.narration, out)
        if not out.is_file() or out.stat().st_size == 0:
            raise TTSError(f"scene {sc.id}: engine produced no audio")
        ch, width, rate, frames = wav_info(out)
        if frames == 0:
            raise TTSError(f"scene {sc.id}: audio has zero length")
        if width != 2:
            raise TTSError(f"scene {sc.id}: expected 16-bit audio, got {width * 8}-bit")
        if params is None:
            params = (ch, width, rate)
        elif params != (ch, width, rate):
            raise TTSError(f"scene {sc.id}: audio format {(ch, width, rate)} != {params}")
        durations[sc.id] = frames / rate
        paths.append(out)

    assert params is not None
    ch, width, rate = params
    timed = apply_timing(plan, durations, pause)
    timed.ensure_valid()

    narration = store.path("narration.wav")
    tmp = narration.with_name("narration.wav.tmp")
    silence = b"\x00" * (round(rate * pause) * ch * width)
    with wave.open(str(tmp), "wb") as dst:
        dst.setnchannels(ch)
        dst.setsampwidth(width)
        dst.setframerate(rate)
        for p in paths:
            with wave.open(str(p), "rb") as src:
                dst.writeframes(src.readframes(src.getnframes()))
            dst.writeframes(silence)
    os.replace(tmp, narration)

    store.write_json(
        "timing.json",
        {
            "engine": engine.name,
            "pause_s": pause,
            "sample_rate": rate,
            "scene_audio_s": durations,
            "total_s": sum(durations.values()) + pause * len(paths),
        },
    )
    store.write_json("plan_timed.json", timed.to_dict())
    return timed
