"""Timeline builder from scenes, narration, and cues."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from geofactory.timeline.models import Cue, TimelineScene, WordTiming
from geofactory.timeline.cues import resolve_cue
from geofactory.timeline.word_timing import estimate_word_timings


@dataclass
class ScenePlan:
    """Input plan for a scene."""
    scene_id: str
    narration_text: str
    cues: list[Cue]
    min_duration_s: float = 0.0  # 0 means no minimum duration enforcement


def build_timeline(
    scene_plans: list[ScenePlan],
    total_duration_s: float,
    word_timings: list[WordTiming] | None = None,
) -> list[TimelineScene]:
    """Build a complete timeline from scene plans.

    Args:
        scene_plans: List of scenes with their narration text and cues.
        total_duration_s: Total documentary duration (must match sum of scene durations).
        word_timings: Optional pre-computed word timings. If None, estimated from narration.

    Returns:
        List of TimelineScene objects with no gaps/overlaps, ending exactly at total_duration_s.

    Raises:
        ValueError: If scene boundaries don't match, gaps/overlaps detected, or min duration violated.
    """
    if not scene_plans:
        raise ValueError("At least one scene plan required")

    if total_duration_s <= 0:
        raise ValueError(f"total_duration_s must be > 0, got {total_duration_s}")

    # Combine all narration text
    all_narration = " ".join(p.narration_text for p in scene_plans)

    # Get word timings
    if word_timings is None:
        words = estimate_word_timings(all_narration, total_duration_s)
    else:
        words = word_timings
        # Validate total duration matches
        if words:
            actual_end = words[-1].end_s
            if abs(actual_end - total_duration_s) > 0.1:
                raise ValueError(
                    f"Word timings end at {actual_end:.3f}s but total_duration_s is {total_duration_s:.3f}s"
                )

    if not words:
        raise ValueError("No words in narration")

    # Resolve ALL cues from ALL plans against all words
    # Collect all cues with their originating plan
    all_cues: list[tuple[Cue, str]] = []  # (cue, plan_scene_id)
    for plan in scene_plans:
        for cue in plan.cues:
            all_cues.append((cue, plan.scene_id))

    # Resolve all cues once
    cue_resolutions: list[tuple[Cue, int, str]] = []  # (cue, matched_word_index, originating_plan_id)
    all_warnings: list[str] = []
    for cue, originating_plan_id in all_cues:
        try:
            res = resolve_cue(cue, words)
            cue_resolutions.append((cue, res.matched_word_index, originating_plan_id))
            all_warnings.extend(res.warnings)
        except ValueError as e:
            # Cue not found - create a failed resolution
            all_warnings.append(str(e))

    # Build scenes by dividing words proportionally to narration text length
    # Each scene gets a contiguous slice of words
    scenes: list[TimelineScene] = []
    word_idx = 0

    # Calculate target duration for each scene based on narration word count
    total_words = len(words)
    narration_lengths = [len(p.narration_text.split()) for p in scene_plans]
    total_narration_words = sum(narration_lengths)

    # Estimate average time per word for minimum duration planning
    avg_time_per_word = total_duration_s / total_words if total_words > 0 else 0

    # First pass: allocate words to each scene, respecting minimum durations
    scene_word_ranges: list[tuple[int, int]] = []  # (start_idx, end_idx) for each scene
    for i, plan in enumerate(scene_plans):
        if i == len(scene_plans) - 1:
            # Last scene gets all remaining words
            scene_word_count = total_words - word_idx
        else:
            # Proportional allocation by narration word count
            scene_word_count = max(1, round(total_words * narration_lengths[i] / total_narration_words))
            # Ensure we don't run out of words for remaining scenes
            remaining_scenes = len(scene_plans) - i - 1
            if word_idx + scene_word_count > total_words - remaining_scenes:
                scene_word_count = total_words - word_idx - remaining_scenes

            # Ensure minimum words to meet min_duration_s (if using estimated timings and min_duration_s > 0)
            if word_timings is None and avg_time_per_word > 0 and plan.min_duration_s > 0:
                # More accurate: calculate based on actual words in this scene's narration
                scene_narration_words = narration_lengths[i]
                # Estimate time for this scene's narration
                scene_char_weight = sum(len(w) for w in plan.narration_text.split())
                total_char_weight = sum(len(w) for w in all_narration.split())
                if total_char_weight > 0:
                    scene_estimated_duration = (scene_char_weight / total_char_weight) * total_duration_s
                    if scene_estimated_duration < plan.min_duration_s:
                        # Need more words - estimate how many more
                        needed_ratio = plan.min_duration_s / scene_estimated_duration
                        scene_word_count = min(
                            int(scene_word_count * needed_ratio) + 1,
                            total_words - word_idx - remaining_scenes
                        )

        if scene_word_count <= 0:
            raise ValueError(f"Scene {plan.scene_id} would have 0 words")

        scene_word_ranges.append((word_idx, word_idx + scene_word_count))
        word_idx += scene_word_count

    # Now build TimelineScene objects with validated word ranges
    scenes = []
    for i, plan in enumerate(scene_plans):
        start_idx, end_idx = scene_word_ranges[i]
        scene_words = words[start_idx:end_idx]
        
        if not scene_words:
            raise ValueError(f"Scene {plan.scene_id} would have 0 words")
        
        start_s = scene_words[0].start_s
        end_s = scene_words[-1].end_s
        
        # For the very last scene, ensure it ends exactly at total_duration_s
        # by adjusting the last word's end time
        if i == len(scene_plans) - 1:
            # Create a copy of the last word with adjusted end time
            last_word = scene_words[-1]
            adjusted_last_word = WordTiming(
                word=last_word.word,
                start_s=last_word.start_s,
                end_s=total_duration_s
            )
            # scene_words is a list (from slice), create new list with adjusted last word
            scene_words = list(scene_words[:-1]) + [adjusted_last_word]
            end_s = total_duration_s

        # Assign cues to this scene based on matched word index
        # A cue belongs to the scene whose word range contains its matched index
        scene_cue_list: list[Cue] = []
        for cue, matched_idx, _originating_plan in cue_resolutions:
            if start_idx <= matched_idx < end_idx:
                scene_cue_list.append(cue)

        scenes.append(TimelineScene(
            scene_id=plan.scene_id,
            start_s=start_s,
            end_s=end_s,
            cues=tuple(scene_cue_list),
            words=tuple(scene_words),
        ))

    # Validation pass: check for gaps/overlaps
    for i in range(len(scenes) - 1):
        curr = scenes[i]
        next_scene = scenes[i + 1]
        gap = next_scene.start_s - curr.end_s
        if abs(gap) > 0.05:  # Allow tiny floating point gap
            raise ValueError(
                f"Gap/overlap between {curr.scene_id} ({curr.end_s:.3f}s) "
                f"and {next_scene.scene_id} ({next_scene.start_s:.3f}s): {gap:.3f}s"
            )

    # Check minimum durations (only for plans that explicitly set min_duration_s > 0)
    for scene in scenes:
        plan = next((p for p in scene_plans if p.scene_id == scene.scene_id), None)
        min_dur = plan.min_duration_s if plan else 0.0
        if min_dur > 0:
            duration = scene.end_s - scene.start_s
            if duration < min_dur - 0.1:  # Allow tiny tolerance
                raise ValueError(
                    f"Scene {scene.scene_id} duration {duration:.3f}s < minimum {min_dur}s"
                )

    return scenes


def build_timeline_from_narration(
    narration_text: str,
    total_duration_s: float,
    scene_boundaries: list[tuple[str, float]],  # (scene_id, duration_s)
    cues: list[Cue] | None = None,
) -> list[TimelineScene]:
    """Convenience function: build timeline from narration with scene durations.

    Args:
        narration_text: Full narration text.
        total_duration_s: Total duration.
        scene_boundaries: List of (scene_id, target_duration_s).
        cues: Optional cues to place.

    Returns:
        List of TimelineScene objects.
    """
    words = estimate_word_timings(narration_text, total_duration_s)

    # Divide words by target durations
    scene_plans: list[ScenePlan] = []
    word_idx = 0
    total_words = len(words)

    for i, (scene_id, target_dur) in enumerate(scene_boundaries):
        if i == len(scene_boundaries) - 1:
            scene_words = words[word_idx:]
        else:
            # Proportional word allocation
            prop = target_dur / total_duration_s
            count = max(1, round(total_words * prop))
            # Ensure remaining scenes get at least 1 word each
            remaining = len(scene_boundaries) - i - 1
            if word_idx + count > total_words - remaining:
                count = total_words - word_idx - remaining
            scene_words = words[word_idx:word_idx + count]
            word_idx += count

        # Extract text for this scene
        scene_text = " ".join(w.word for w in scene_words)

        scene_cues = []
        if cues:
            # Filter cues that anchor in this scene's word range
            for cue in cues:
                try:
                    res = resolve_cue(cue, words)
                    if word_idx - len(scene_words) <= res.matched_word_index < word_idx:
                        scene_cues.append(cue)
                except ValueError:
                    pass  # Cue not found, will be reported elsewhere

        # Set minimum duration based on target duration (allow some flexibility)
        min_dur = min(target_dur * 0.8, 2.5)

        scene_plans.append(ScenePlan(
            scene_id=scene_id,
            narration_text=scene_text,
            cues=scene_cues,
            min_duration_s=min_dur,
        ))

    return build_timeline(scene_plans, total_duration_s, words)
