import unittest

from geofactory.timeline.models import WordTiming, TimelineScene
from geofactory.timeline.remotion_props import (
    REMOTION_FPS,
    export_remotion_props,
    seconds_to_frames,
    validate_remotion_props,
)


def scene(scene_id, start, end, words):
    timings = tuple(WordTiming(w, float(i), float(i + 0.5)) for i, w in enumerate(words, start=int(start)))
    # Rebuild timings as an exact contiguous range for scene validation.
    span = end - start
    timings = tuple(
        WordTiming(w, start + span * i / len(words), start + span * (i + 1) / len(words))
        for i, w in enumerate(words)
    )
    return TimelineScene(scene_id, start, end, (), timings)


class RemotionPropsTests(unittest.TestCase):
    def setUp(self):
        self.scenes = [
            scene("sc-001", 0.0, 2.0, ["hello", "world"]),
            scene("sc-002", 2.0, 5.5, ["second", "scene"]),
        ]

    def test_valid_export_matches_remotion_shape(self):
        props = export_remotion_props(self.scenes, job_id="job-1", title="Test")
        self.assertEqual(props["fps"], 30)
        self.assertEqual(props["width"], 1920)
        self.assertEqual(props["height"], 1080)
        self.assertEqual(props["scenes"][0]["scene_id"], "sc-001")
        self.assertEqual(props["scenes"][0]["narration"], "hello world")
        self.assertEqual(validate_remotion_props(props), [])

    def test_seconds_to_frames_uses_30_fps(self):
        self.assertEqual(seconds_to_frames(1.0), 30)
        self.assertEqual(seconds_to_frames(1.001), 30)
        self.assertEqual(seconds_to_frames(1.02), 31)

    def test_missing_field_is_error(self):
        props = export_remotion_props(self.scenes)
        del props["title"]
        with self.assertRaises(ValueError):
            validate_remotion_props(props)

    def test_missing_scene_field_is_error(self):
        props = export_remotion_props(self.scenes)
        del props["scenes"][0]["narration"]
        with self.assertRaises(ValueError):
            validate_remotion_props(props)

    def test_empty_scenes_error(self):
        with self.assertRaises(ValueError):
            export_remotion_props([])

    def test_duplicate_scene_ids_are_rejected(self):
        duplicate = [
            scene("sc-001", 0.0, 1.0, ["a"]),
            scene("sc-001", 1.0, 2.0, ["b"]),
        ]
        with self.assertRaises(ValueError):
            export_remotion_props(duplicate)

    def test_scene_totals_match_audio_duration(self):
        props = export_remotion_props(self.scenes)
        total = props["scenes"][-1]["end_s"]
        sum_frames = sum(s["duration_frames"] for s in props["scenes"])
        self.assertEqual(total, 5.5)
        self.assertEqual(sum_frames, total * REMOTION_FPS)

    def test_negative_seconds_error(self):
        with self.assertRaises(ValueError):
            seconds_to_frames(-1)

    def test_invalid_fps_error(self):
        with self.assertRaises(ValueError):
            export_remotion_props(self.scenes, fps=0)

    def test_scene_details_are_used(self):
        props = export_remotion_props(
            self.scenes,
            scene_details={"sc-001": {"visual_objective": "map_context", "camera": "push_in"}},
        )
        self.assertEqual(props["scenes"][0]["visual_objective"], "map_context")
        self.assertEqual(props["scenes"][0]["camera"], "push_in")

    def test_frame_fields_are_present(self):
        props = export_remotion_props(self.scenes)
        first = props["scenes"][0]
        self.assertEqual(first["start_frame"], 0)
        self.assertEqual(first["end_frame"], 60)
        self.assertEqual(first["duration_frames"], 60)

    def test_custom_fps_frames(self):
        props = export_remotion_props(self.scenes, fps=24)
        self.assertEqual(props["scenes"][1]["end_frame"], 132)

    def test_custom_dimensions(self):
        props = export_remotion_props(self.scenes, width=1280, height=720)
        self.assertEqual(props["width"], 1280)
        self.assertEqual(props["height"], 720)

    def test_out_of_order_scenes_error(self):
        scenes = [
            scene("sc-001", 2.0, 3.0, ["a"]),
            scene("sc-002", 1.0, 2.0, ["b"]),
        ]
        with self.assertRaises(ValueError):
            export_remotion_props(scenes)

    def test_overlap_allowed_only_small_gap_tolerance(self):
        scenes = [
            scene("sc-001", 0.0, 2.0, ["a"]),
            scene("sc-002", 1.9, 3.0, ["b"]),
        ]
        with self.assertRaises(ValueError):
            export_remotion_props(scenes)

    def test_non_mapping_details_error(self):
        with self.assertRaises(ValueError):
            export_remotion_props(self.scenes, scene_details={"sc-001": "bad"})

    def test_empty_job_id_error(self):
        with self.assertRaises(ValueError):
            export_remotion_props(self.scenes, job_id=" ")

    def test_empty_title_error(self):
        with self.assertRaises(ValueError):
            export_remotion_props(self.scenes, title=" ")


if __name__ == "__main__":
    unittest.main()
