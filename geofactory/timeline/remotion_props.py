"""Export timeline data to the Remotion SceneManifest inputProps shape.

This module is offline-only and does not run Node or Remotion.  The Python
shape intentionally mirrors ``studio/remotion/src/compositions/DynamicDocumentary.tsx``.
UNVERIFIED: no browser/Node render has been performed for this export.
"""

from __future__ import annotations

from typing import Iterable, Mapping, Any

from geofactory.timeline.models import TimelineScene

REMOTION_FPS = 30
REMOTION_WIDTH = 1920
REMOTION_HEIGHT = 1080


def seconds_to_frames(seconds: float, fps: int = REMOTION_FPS) -> int:
    """Convert seconds to whole Remotion frames, rounding to nearest frame."""
    if not isinstance(seconds, (int, float)) or isinstance(seconds, bool):
        raise ValueError("seconds must be a number")
    if seconds < 0:
        raise ValueError("seconds must be >= 0")
    if fps <= 0:
        raise ValueError("fps must be positive")
    return int(round(float(seconds) * fps))


def export_remotion_props(
    scenes: Iterable[TimelineScene],
    *,
    job_id: str = "timeline-export",
    title: str = "Documentary",
    fps: int = REMOTION_FPS,
    width: int = REMOTION_WIDTH,
    height: int = REMOTION_HEIGHT,
    scene_details: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Convert TimelineScene objects to Remotion SceneManifest inputProps."""
    scene_list = list(scenes)
    if not scene_list:
        raise ValueError("At least one timeline scene required")
    if fps <= 0 or width <= 0 or height <= 0:
        raise ValueError("fps, width, and height must be positive")
    if not isinstance(job_id, str) or not job_id.strip():
        raise ValueError("job_id is required")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("title is required")

    details = scene_details or {}
    props_scenes: list[dict[str, Any]] = []
    previous_end = 0.0
    for scene in scene_list:
        if not isinstance(scene, TimelineScene):
            raise ValueError("Each scene must be a TimelineScene")
        if scene.end_s <= scene.start_s:
            raise ValueError(f"{scene.scene_id}: end_s must follow start_s")
        if scene.start_s < previous_end - 0.05:
            raise ValueError(f"{scene.scene_id}: scenes overlap or are out of order")
        detail = details.get(scene.scene_id, {})
        if not isinstance(detail, Mapping):
            raise ValueError(f"{scene.scene_id}: scene details must be an object")
        props_scenes.append({
            "scene_id": scene.scene_id,
            "narration": " ".join(word.word for word in scene.words),
            "start_s": float(scene.start_s),
            "end_s": float(scene.end_s),
            "start_frame": seconds_to_frames(scene.start_s, fps),
            "end_frame": seconds_to_frames(scene.end_s, fps),
            "duration_frames": seconds_to_frames(scene.end_s - scene.start_s, fps),
            "visual_objective": str(detail.get("visual_objective", "cinematic_footage")),
            "engine": str(detail.get("engine", "remotion")),
            "animation_type": str(detail.get("animation_type", "camera_pan")),
            "camera": str(detail.get("camera", "static")),
            "text_overlays": list(detail.get("text_overlays", [])),
            "transition": str(detail.get("transition", "cut")),
            "sound_fx": list(detail.get("sound_fx", [])),
            "source_ids": list(detail.get("source_ids", [])),
            "rationale": str(detail.get("rationale", "")),
        })
        previous_end = scene.end_s

    result = {
        "job_id": job_id,
        "title": title,
        "fps": fps,
        "width": width,
        "height": height,
        "scenes": props_scenes,
    }
    validate_remotion_props(result)
    return result


def validate_remotion_props(props: Mapping[str, Any]) -> list[str]:
    """Validate props against the DynamicDocumentary SceneManifest shape."""
    errors: list[str] = []
    required_root = ("job_id", "title", "fps", "width", "height", "scenes")
    for key in required_root:
        if key not in props:
            errors.append(f"missing field: {key}")
    if errors:
        raise ValueError("; ".join(errors))
    if not isinstance(props["job_id"], str) or not props["job_id"].strip():
        errors.append("job_id must be a non-empty string")
    if not isinstance(props["title"], str) or not props["title"].strip():
        errors.append("title must be a non-empty string")
    for key in ("fps", "width", "height"):
        if not isinstance(props[key], int) or isinstance(props[key], bool) or props[key] <= 0:
            errors.append(f"{key} must be a positive integer")
    if not isinstance(props["scenes"], list) or not props["scenes"]:
        errors.append("scenes must be a non-empty list")
        if errors:
            raise ValueError("; ".join(errors))

    required_scene = (
        "scene_id", "narration", "start_s", "end_s",
        "visual_objective", "engine", "animation_type", "camera",
        "text_overlays", "transition", "sound_fx", "source_ids", "rationale",
    )
    fps = props["fps"]
    previous_end_frame = 0
    seen_ids: set[str] = set()
    for index, scene in enumerate(props["scenes"]):
        if not isinstance(scene, Mapping):
            errors.append(f"scene {index}: must be an object")
            continue
        for key in required_scene:
            if key not in scene:
                errors.append(f"scene {index}: missing field: {key}")
        if "scene_id" not in scene or not isinstance(scene["scene_id"], str):
            errors.append(f"scene {index}: scene_id must be a string")
        elif scene["scene_id"] in seen_ids:
            errors.append(f"duplicate scene_id: {scene['scene_id']}")
        else:
            seen_ids.add(scene["scene_id"])
        for key in ("start_s", "end_s"):
            if key in scene and (not isinstance(scene[key], (int, float)) or isinstance(scene[key], bool)):
                errors.append(f"scene {index}: {key} must be a number")
        if "start_s" in scene and "end_s" in scene:
            start, end = scene["start_s"], scene["end_s"]
            if isinstance(start, (int, float)) and isinstance(end, (int, float)):
                if end <= start:
                    errors.append(f"scene {index}: end_s must follow start_s")
                start_frame = seconds_to_frames(start, fps)
                end_frame = seconds_to_frames(end, fps)
                if end_frame <= start_frame:
                    errors.append(f"scene {index}: duration must contain at least one frame")
                if start_frame < previous_end_frame:
                    errors.append(f"scene {index}: scenes overlap or are out of order")
                previous_end_frame = end_frame
        for key in ("text_overlays", "sound_fx", "source_ids"):
            if key in scene and not isinstance(scene[key], list):
                errors.append(f"scene {index}: {key} must be a list")

    if errors:
        raise ValueError("; ".join(errors))
    return []
