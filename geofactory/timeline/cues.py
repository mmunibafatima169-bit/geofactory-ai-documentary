"""Cue resolution to absolute timestamps."""

from __future__ import annotations

from typing import Any

from geofactory.timeline.models import Cue, CueResolution, WordTiming


def _normalize(text: str) -> str:
    """Normalize for matching: lowercase, remove punctuation, collapse whitespace."""
    import re
    return re.sub(r'[^\w\s]', '', text.lower()).strip()


def resolve_cue(cue: Cue, words: list[WordTiming]) -> CueResolution:
    """Resolve a cue to an absolute timestamp by finding its anchor text.

    Args:
        cue: The cue to resolve.
        words: List of word timings from narration.

    Returns:
        CueResolution with absolute_time_s, matched index, and any warnings.

    Raises:
        ValueError: If anchor_text not found or occurrence out of range.
    """
    if not words:
        raise ValueError("Cannot resolve cue: no word timings provided")

    anchor_norm = _normalize(cue.anchor_text)
    if not anchor_norm:
        raise ValueError("Cue anchor_text cannot be empty after normalization")

    # Build normalized word list for searching
    word_norms = [_normalize(w.word) for w in words]

    # Find all matches (can be multi-word anchor)
    anchor_words = anchor_norm.split()
    matches: list[int] = []

    if len(anchor_words) == 1:
        # Single word anchor - exact match
        target = anchor_words[0]
        for i, wn in enumerate(word_norms):
            if wn == target:
                matches.append(i)
    else:
        # Multi-word anchor - sliding window match
        for i in range(len(word_norms) - len(anchor_words) + 1):
            if word_norms[i:i + len(anchor_words)] == anchor_words:
                matches.append(i)

    if not matches:
        raise ValueError(
            f"Cue '{cue.id}' anchor_text '{cue.anchor_text}' not found in narration. "
            f"Available words (first 50): {[w.word for w in words[:50]]}"
        )

    if cue.occurrence < 1 or cue.occurrence > len(matches):
        raise ValueError(
            f"Cue '{cue.id}' occurrence {cue.occurrence} out of range "
            f"(found {len(matches)} matches)"
        )

    matched_index = matches[cue.occurrence - 1]
    matched_word = words[matched_index]
    absolute_time = matched_word.start_s + cue.offset_s

    warnings: list[str] = []
    if absolute_time < 0:
        warnings.append(f"Cue '{cue.id}' resolved to negative time {absolute_time:.3f}s, clamping to 0")
    if cue.duration_s < 0:
        warnings.append(f"Cue '{cue.id}' has negative duration {cue.duration_s}")

    return CueResolution(
        cue=cue,
        absolute_time_s=absolute_time,
        matched_word_index=matched_index,
        matched_word=matched_word.word,
        warnings=warnings,
    )


def resolve_cues(cues: list[Cue], words: list[WordTiming]) -> list[CueResolution]:
    """Resolve multiple cues, collecting all warnings."""
    resolutions: list[CueResolution] = []
    all_warnings: list[str] = []

    for cue in cues:
        try:
            res = resolve_cue(cue, words)
            resolutions.append(res)
            all_warnings.extend(res.warnings)
        except ValueError as e:
            # Create a failed resolution with error info
            resolutions.append(CueResolution(
                cue=cue,
                absolute_time_s=0.0,
                matched_word_index=-1,
                matched_word="",
                warnings=[str(e)],
            ))

    return resolutions
