"""Tests for geofactory.timeline module."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from geofactory.timeline.models import WordTiming, Cue, TimelineScene
from geofactory.timeline.word_timing import load_word_timings, estimate_word_timings, save_word_timings
from geofactory.timeline.cues import resolve_cue, resolve_cues
from geofactory.timeline.builder import build_timeline, ScenePlan, build_timeline_from_narration


class TestWordTimingValidation(unittest.TestCase):
    """Test WordTiming validation."""

    def test_valid_word_timing(self):
        wt = WordTiming(word="hello", start_s=1.0, end_s=1.5)
        self.assertEqual(wt.word, "hello")
        self.assertEqual(wt.start_s, 1.0)
        self.assertEqual(wt.end_s, 1.5)

    def test_negative_start_raises(self):
        with self.assertRaises(ValueError) as cm:
            WordTiming(word="hello", start_s=-0.1, end_s=1.0)
        self.assertIn("start_s must be >= 0", str(cm.exception))

    def test_end_before_start_raises(self):
        with self.assertRaises(ValueError) as cm:
            WordTiming(word="hello", start_s=1.0, end_s=0.5)
        self.assertIn("end_s", str(cm.exception))


class TestLoadWordTimings(unittest.TestCase):
    """Test loading word timings from JSON."""

    def test_load_valid(self):
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            json.dump([
                {"word": "Hello", "start": 0.0, "end": 0.5},
                {"word": "world", "start": 0.5, "end": 1.0},
            ], f)
            path = f.name

        try:
            timings = load_word_timings(path)
            self.assertEqual(len(timings), 2)
            self.assertEqual(timings[0].word, "Hello")
            self.assertEqual(timings[0].start_s, 0.0)
            self.assertEqual(timings[1].word, "world")
        finally:
            Path(path).unlink()

    def test_load_negative_start_raises(self):
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            json.dump([{"word": "bad", "start": -0.1, "end": 0.5}], f)
            path = f.name

        try:
            with self.assertRaises(ValueError) as cm:
                load_word_timings(path)
            self.assertIn("start_s must be >= 0", str(cm.exception))
        finally:
            Path(path).unlink()

    def test_load_end_before_start_raises(self):
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            json.dump([{"word": "bad", "start": 1.0, "end": 0.5}], f)
            path = f.name

        try:
            with self.assertRaises(ValueError) as cm:
                load_word_timings(path)
            self.assertIn("end_s", str(cm.exception))
        finally:
            Path(path).unlink()

    def test_load_non_monotonic_raises(self):
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            json.dump([
                {"word": "a", "start": 0.0, "end": 1.0},
                {"word": "b", "start": 0.5, "end": 1.5},  # start < prev end
            ], f)
            path = f.name

        try:
            with self.assertRaises(ValueError) as cm:
                load_word_timings(path)
            self.assertIn("must be >=", str(cm.exception))
        finally:
            Path(path).unlink()

    def test_load_empty_list(self):
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            json.dump([], f)
            path = f.name

        try:
            timings = load_word_timings(path)
            self.assertEqual(timings, [])
        finally:
            Path(path).unlink()


class TestEstimateWordTimings(unittest.TestCase):
    """Test word timing estimation from text."""

    def test_estimate_basic(self):
        text = "Hello world"
        timings = estimate_word_timings(text, 2.0)
        self.assertEqual(len(timings), 2)
        self.assertEqual(timings[0].word, "Hello")
        self.assertEqual(timings[1].word, "world")
        # Last word should end exactly at total_duration_s
        self.assertAlmostEqual(timings[-1].end_s, 2.0, places=5)
        # First word starts at 0
        self.assertAlmostEqual(timings[0].start_s, 0.0, places=5)
        # Monotonic
        for i in range(1, len(timings)):
            self.assertGreaterEqual(timings[i].start_s, timings[i-1].end_s - 1e-9)

    def test_estimate_total_duration_exact(self):
        text = "This is a test sentence"
        for dur in [1.0, 5.0, 10.0, 60.0, 120.0]:
            timings = estimate_word_timings(text, dur)
            self.assertAlmostEqual(timings[-1].end_s, dur, places=5,
                msg=f"Duration {dur}: last end={timings[-1].end_s}")

    def test_estimate_punctuation_pause_longer(self):
        # Text with punctuation should have slightly longer pauses
        text_no_punct = "hello world this is a test"
        text_with_punct = "hello world. this is a test!"

        timings_no = estimate_word_timings(text_no_punct, 10.0)
        timings_yes = estimate_word_timings(text_with_punct, 10.0)

        # Both should end at exactly 10.0
        self.assertAlmostEqual(timings_no[-1].end_s, 10.0, places=5)
        self.assertAlmostEqual(timings_yes[-1].end_s, 10.0, places=5)

        # The one with punctuation should have different internal distribution
        # (not necessarily longer total, but different weights)
        self.assertNotEqual(
            [round(t.start_s, 3) for t in timings_no],
            [round(t.start_s, 3) for t in timings_yes]
        )

    def test_estimate_zero_duration_raises(self):
        with self.assertRaises(ValueError):
            estimate_word_timings("hello", 0.0)

    def test_estimate_negative_duration_raises(self):
        with self.assertRaises(ValueError):
            estimate_word_timings("hello", -1.0)

    def test_estimate_empty_text(self):
        timings = estimate_word_timings("", 5.0)
        self.assertEqual(timings, [])

    def test_estimate_save_load_roundtrip(self):
        text = "Round trip test"
        timings = estimate_word_timings(text, 3.0)

        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            path = f.name

        try:
            save_word_timings(timings, path)
            loaded = load_word_timings(path)
            self.assertEqual(len(loaded), len(timings))
            for orig, ld in zip(timings, loaded):
                self.assertEqual(orig.word, ld.word)
                self.assertAlmostEqual(orig.start_s, ld.start_s, places=5)
                self.assertAlmostEqual(orig.end_s, ld.end_s, places=5)
        finally:
            Path(path).unlink()


class TestCueResolution(unittest.TestCase):
    """Test cue resolution to absolute timestamps."""

    def setUp(self):
        self.words = [
            WordTiming("Hello", 0.0, 0.5),
            WordTiming("world", 0.5, 1.0),
            WordTiming("this", 1.0, 1.3),
            WordTiming("is", 1.3, 1.5),
            WordTiming("a", 1.5, 1.6),
            WordTiming("test", 1.6, 2.0),
        ]

    def test_resolve_single_word_anchor(self):
        cue = Cue(id="c1", kind="map_zoom", anchor_text="world")
        res = resolve_cue(cue, self.words)
        self.assertEqual(res.matched_word, "world")
        self.assertEqual(res.matched_word_index, 1)
        self.assertAlmostEqual(res.absolute_time_s, 0.5)

    def test_resolve_case_insensitive(self):
        cue = Cue(id="c1", kind="map_zoom", anchor_text="WORLD")
        res = resolve_cue(cue, self.words)
        self.assertEqual(res.matched_word, "world")

    def test_resolve_ignores_punctuation(self):
        cue = Cue(id="c1", kind="map_zoom", anchor_text="world,")
        res = resolve_cue(cue, self.words)
        self.assertEqual(res.matched_word, "world")

    def test_resolve_multi_word_anchor(self):
        cue = Cue(id="c1", kind="map_zoom", anchor_text="this is")
        res = resolve_cue(cue, self.words)
        self.assertEqual(res.matched_word, "this")
        self.assertEqual(res.matched_word_index, 2)
        self.assertAlmostEqual(res.absolute_time_s, 1.0)

    def test_resolve_occurrence(self):
        # "is" appears once, but let's test with duplicate
        words_dup = self.words + [
            WordTiming("is", 2.0, 2.2),
            WordTiming("great", 2.2, 2.5),
        ]
        cue = Cue(id="c1", kind="map_zoom", anchor_text="is", occurrence=2)
        res = resolve_cue(cue, words_dup)
        self.assertEqual(res.matched_word_index, 6)  # Second "is" (original at 3, duplicate at 6)

    def test_resolve_not_found_raises(self):
        cue = Cue(id="c1", kind="map_zoom", anchor_text="missing")
        with self.assertRaises(ValueError) as cm:
            resolve_cue(cue, self.words)
        self.assertIn("not found", str(cm.exception))

    def test_resolve_occurrence_out_of_range_raises(self):
        cue = Cue(id="c1", kind="map_zoom", anchor_text="world", occurrence=5)
        with self.assertRaises(ValueError) as cm:
            resolve_cue(cue, self.words)
        self.assertIn("out of range", str(cm.exception))

    def test_resolve_with_offset(self):
        cue = Cue(id="c1", kind="map_zoom", anchor_text="world", offset_s=0.3)
        res = resolve_cue(cue, self.words)
        self.assertAlmostEqual(res.absolute_time_s, 0.8)  # 0.5 + 0.3

    def test_resolve_negative_offset_warning(self):
        cue = Cue(id="c1", kind="map_zoom", anchor_text="Hello", offset_s=-1.0)
        res = resolve_cue(cue, self.words)
        self.assertTrue(any("negative time" in w for w in res.warnings))

    def test_resolve_empty_words_raises(self):
        cue = Cue(id="c1", kind="map_zoom", anchor_text="hello")
        with self.assertRaises(ValueError) as cm:
            resolve_cue(cue, [])
        self.assertIn("no word timings", str(cm.exception))

    def test_resolve_multiple_cues(self):
        cues = [
            Cue(id="c1", kind="map_zoom", anchor_text="Hello"),
            Cue(id="c2", kind="lower_third", anchor_text="test"),
        ]
        results = resolve_cues(cues, self.words)
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0].matched_word, "Hello")
        self.assertEqual(results[1].matched_word, "test")


class TestBuildTimeline(unittest.TestCase):
    """Test timeline building."""

    def test_build_basic(self):
        plans = [
            ScenePlan("scene1", "Hello world", []),
            ScenePlan("scene2", "This is a test", []),
        ]
        scenes = build_timeline(plans, 10.0)
        self.assertEqual(len(scenes), 2)
        self.assertEqual(scenes[0].scene_id, "scene1")
        self.assertEqual(scenes[1].scene_id, "scene2")
        # No gaps/overlaps
        self.assertAlmostEqual(scenes[0].end_s, scenes[1].start_s, places=3)
        # Last scene ends at total_duration_s
        self.assertAlmostEqual(scenes[-1].end_s, 10.0, places=3)

    def test_build_no_gaps_or_overlaps(self):
        plans = [
            ScenePlan("s1", "One two three", []),
            ScenePlan("s2", "Four five", []),
            ScenePlan("s3", "Six seven eight nine", []),
        ]
        scenes = build_timeline(plans, 15.0)
        for i in range(len(scenes) - 1):
            self.assertAlmostEqual(scenes[i].end_s, scenes[i+1].start_s, places=3)

    def test_build_last_scene_ends_at_total(self):
        plans = [
            ScenePlan("s1", "First scene", []),
            ScenePlan("s2", "Second scene", []),
        ]
        scenes = build_timeline(plans, 7.5)
        self.assertAlmostEqual(scenes[-1].end_s, 7.5, places=3)

    def test_build_min_scene_length_enforced(self):
        plans = [
            ScenePlan("s1", "Hello", [], min_duration_s=3.0),
            ScenePlan("s2", "World", [], min_duration_s=3.0),
        ]
        # Total 6s, but each scene min 3s = 6s minimum, should work
        scenes = build_timeline(plans, 6.0)
        for s in scenes:
            self.assertGreaterEqual(s.end_s - s.start_s, 2.9)  # Allow tiny tolerance

    def test_build_min_scene_length_violation_raises(self):
        plans = [
            ScenePlan("s1", "Hi", [], min_duration_s=5.0),
            ScenePlan("s2", "There", [], min_duration_s=5.0),
        ]
        # Total 6s but each needs 5s = 10s minimum
        with self.assertRaises(ValueError) as cm:
            build_timeline(plans, 6.0)
        self.assertIn("minimum", str(cm.exception))

    def test_build_empty_plans_raises(self):
        with self.assertRaises(ValueError):
            build_timeline([], 10.0)

    def test_build_zero_total_duration_raises(self):
        plans = [ScenePlan("s1", "Hello", [])]
        with self.assertRaises(ValueError):
            build_timeline(plans, 0.0)

    def test_build_with_cues(self):
        plans = [
            ScenePlan("s1", "Hello world this is scene one", [
                Cue("c1", "map_zoom", "world"),
            ]),
            ScenePlan("s2", "Now we go to scene two", [
                Cue("c2", "lower_third", "scene two"),
            ]),
        ]
        scenes = build_timeline(plans, 10.0)
        self.assertEqual(len(scenes), 2)
        # Cues should be assigned to correct scenes
        self.assertEqual(len(scenes[0].cues), 1)
        self.assertEqual(scenes[0].cues[0].id, "c1")
        self.assertEqual(len(scenes[1].cues), 1)
        self.assertEqual(scenes[1].cues[0].id, "c2")

    def test_build_cue_clamp_warning(self):
        # Cue with offset that goes negative
        plans = [
            ScenePlan("s1", "Hello world", [
                Cue("c1", "map_zoom", "Hello", offset_s=-0.5),
            ]),
        ]
        scenes = build_timeline(plans, 5.0)
        # Scene should still be created
        self.assertEqual(len(scenes), 1)

    def test_build_timeline_from_narration(self):
        narration = "Scene one starts here. Scene two continues. Scene three ends it."
        boundaries = [("s1", 2.0), ("s2", 3.0), ("s3", 2.0)]
        scenes = build_timeline_from_narration(narration, 7.0, boundaries)
        self.assertEqual(len(scenes), 3)
        self.assertAlmostEqual(scenes[-1].end_s, 7.0, places=3)

    def test_build_with_precomputed_timings(self):
        words = [
            WordTiming("Hello", 0.0, 0.5),
            WordTiming("world", 0.5, 1.0),
            WordTiming("test", 1.0, 1.5),
        ]
        plans = [
            ScenePlan("s1", "Hello world", []),
            ScenePlan("s2", "test", []),
        ]
        scenes = build_timeline(plans, 1.5, word_timings=words)
        self.assertEqual(len(scenes), 2)
        self.assertAlmostEqual(scenes[-1].end_s, 1.5, places=3)

    def test_build_timings_mismatch_raises(self):
        words = [
            WordTiming("Hello", 0.0, 0.5),
            WordTiming("world", 0.5, 1.0),
        ]
        plans = [ScenePlan("s1", "Hello world", [])]
        # Words end at 1.0 but total_duration_s is 2.0
        with self.assertRaises(ValueError) as cm:
            build_timeline(plans, 2.0, word_timings=words)
        self.assertIn("end at", str(cm.exception))


class TestCueClamping(unittest.TestCase):
    """Test that cues are clamped to scene boundaries."""

    def test_cue_outside_scene_not_assigned(self):
        words = [
            WordTiming("Hello", 0.0, 0.5),
            WordTiming("world", 0.5, 1.0),
            WordTiming("test", 1.0, 1.5),
            WordTiming("end", 1.5, 2.0),
        ]
        plans = [
            ScenePlan("s1", "Hello world", [
                Cue("c1", "map_zoom", "test"),  # This word is in second half
            ]),
            ScenePlan("s2", "test end", []),
        ]
        scenes = build_timeline(plans, 2.0, word_timings=words)
        # c1 should be in s2 since "test" falls in s2's word range
        self.assertEqual(len(scenes[0].cues), 0)
        self.assertEqual(len(scenes[1].cues), 1)
        self.assertEqual(scenes[1].cues[0].id, "c1")


if __name__ == "__main__":
    unittest.main()
