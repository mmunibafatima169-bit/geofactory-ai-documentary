"""Split a scene's audio duration across its visuals."""
from __future__ import annotations

import math
from dataclasses import replace

from .models import MAX_VISUAL_S, MIN_VISUAL_S, DocumentaryPlan


class TimingError(ValueError):
    """Audio length cannot be matched by the planned visuals."""


def allocate(
    weights: list[float],
    total: float,
    lo: float = MIN_VISUAL_S,
    hi: float = MAX_VISUAL_S,
) -> list[float]:
    """Split `total` seconds proportionally to weights, each part within [lo, hi]."""
    n = len(weights)
    if n == 0:
        raise TimingError("no visuals to time")
    if any(w <= 0 for w in weights):
        raise TimingError("weights must be positive")
    eps = 1e-9
    if total < n * lo - eps or total > n * hi + eps:
        raise TimingError(f"{total:.2f}s cannot be split into {n} parts of {lo}-{hi}s")
    result = [0.0] * n
    free = list(range(n))
    remaining = total
    while free:
        wsum = sum(weights[i] for i in free)
        prop = {i: remaining * weights[i] / wsum for i in free}
        low = [i for i in free if prop[i] < lo - eps]
        high = [i for i in free if prop[i] > hi + eps]
        if not low and not high:
            for i in free:
                result[i] = prop[i]
            break
        clamp = low if low else high
        value = lo if low else hi
        for i in clamp:
            result[i] = value
            remaining -= value
        free = [i for i in free if i not in clamp]
    if abs(sum(result) - total) > 1e-6:
        raise TimingError(f"could not allocate {total:.2f}s exactly")
    return result


def apply_timing(
    plan: DocumentaryPlan, narration_seconds: dict[str, float], pause: float
) -> DocumentaryPlan:
    """Return a copy of plan whose visuals exactly cover each scene's audio + pause."""
    problems: list[str] = []
    scenes = []
    for sc in plan.scenes:
        if sc.id not in narration_seconds:
            problems.append(f"scene {sc.id}: no narration audio")
            continue
        if not sc.visuals:
            problems.append(f"scene {sc.id}: no visuals")
            continue
        total = narration_seconds[sc.id] + pause
        n = len(sc.visuals)
        try:
            secs = allocate([v.seconds for v in sc.visuals], total)
        except TimingError:
            need_min = math.ceil(total / MAX_VISUAL_S)
            need_max = math.floor(total / MIN_VISUAL_S)
            problems.append(
                f"scene {sc.id}: {total:.1f}s of audio needs "
                f"{need_min}-{need_max} visuals, has {n}"
            )
            continue
        visuals = [replace(v, seconds=s) for v, s in zip(sc.visuals, secs)]
        scenes.append(replace(sc, visuals=visuals))
    if problems:
        raise TimingError("; ".join(problems))
    return replace(plan, scenes=scenes)
