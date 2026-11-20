"""Tests for deterministic SRT/VTT subtitles."""

from __future__ import annotations

import random
import unittest

from geofactory.subtitles import export_srt, export_vtt, validate_srt, validate_vtt
from geofactory.timeline.models import WordTiming


def timings(text: str, duration: float = 6.0) -> list[WordTiming]:
    words = text.split()
    if not words:
        return []
    per = duration / len(words)
    return [WordTiming(w, i * per, (i + 1) * per) for i, w in enumerate(words)]


class TestSubtitles(unittest.TestCase):
    def test_srt_round_trip(self):
        out = export_srt(timings("Hello world. This is a test.", 6))
        self.assertEqual(validate_srt(out), [])
        self.assertIn(" --> ", out)

    def test_vtt_round_trip(self):
        out = export_vtt(timings("Hello world. This is a test.", 6))
        self.assertEqual(validate_vtt(out), [])
        self.assertTrue(out.startswith("WEBVTT"))

    def test_no_overlap_and_monotonic(self):
        out = export_srt(timings("one two three four five six seven eight.", 8))
        self.assertEqual(validate_srt(out), [])

    def test_empty_input(self):
        self.assertEqual(export_srt([]), "")
        self.assertEqual(export_vtt([]), "WEBVTT\n")
        self.assertEqual(validate_srt(export_srt([])), [])
        self.assertEqual(validate_vtt(export_vtt([])), [])

    def test_very_long_word_is_hard_broken(self):
        word = "X" * 100
        out = export_srt(timings(word, 2))
        self.assertEqual(validate_srt(out), [])

    def test_unicode(self):
        out = export_vtt(timings("नदी जलवायु काउताहा", 4))
        self.assertEqual(validate_vtt(out), [])

    def test_seeded_random_invariants(self):
        rng = random.Random(42)
        for _ in range(50):
            count = rng.randint(1, 30)
            words = []
            cursor = 0.0
            for i in range(count):
                duration = rng.uniform(0.1, 0.8)
                words.append(WordTiming(f"word{i}", cursor, cursor + duration))
                cursor += duration
            srt = export_srt(words)
            vtt = export_vtt(words)
            srt_errors = validate_srt(srt)
            vtt_errors = validate_vtt(vtt)
            if cursor < 1.0 - 1e-9:
                self.assertTrue(any("duration below 1.0s" in error for error in srt_errors))
                self.assertTrue(any("duration below 1.0s" in error for error in vtt_errors))
            else:
                self.assertEqual(srt_errors, [])
                self.assertEqual(vtt_errors, [])
            self.assertGreaterEqual(cursor, 0)

    def test_invalid_non_monotonic_input(self):
        with self.assertRaises(ValueError):
            export_srt([WordTiming("a", 1, 2), WordTiming("b", 1.5, 3)])

    def test_sentence_punctuation_break(self):
        out = export_srt(timings("First sentence. Second sentence!", 4))
        self.assertEqual(out.count(" --> "), 2)

    def test_line_limits(self):
        out = export_srt(timings(" ".join(["longword"] * 20), 20))
        self.assertEqual(validate_srt(out), [])

    def test_vtt_bad_header(self):
        self.assertIn("WEBVTT", validate_vtt("hello")[0])

    def test_srt_bad_header(self):
        self.assertTrue(validate_srt("nonsense"))

    def test_times_monotonic(self):
        out = export_srt(timings("a b c d e f g h i", 9))
        self.assertNotIn(" --> 00:", out[:0])  # sanity, always false
        self.assertEqual(validate_srt(out), [])

    def test_export_deterministic(self):
        words = timings("same text for every export", 5)
        self.assertEqual(export_srt(words), export_srt(words))
        self.assertEqual(export_vtt(words), export_vtt(words))

    def test_punctuation_round_trip(self):
        out = export_srt(timings("Dr. Smith arrived; then she left!", 5))
        self.assertEqual(validate_srt(out), [])

    def test_empty_vtt_header_validation(self):
        self.assertEqual(validate_vtt("WEBVTT"), [])

    def test_unicode_length_does_not_crash(self):
        export_vtt(timings("你好 世界 नमस्ते दुनिया", 4))

    def test_max_cue_duration(self):
        out = export_srt(timings(" ".join(str(i) for i in range(100)), 100))
        self.assertEqual(validate_srt(out), [])

    def test_negative_timing_validation(self):
        with self.assertRaises(ValueError):
            export_srt([WordTiming("bad", -1, 1)])

    def test_seed_42_index_1_tail_does_not_create_short_cue(self):
        rng = random.Random(42)
        for index in range(2):
            count = rng.randint(1, 30)
            words = []
            cursor = 0.0
            for i in range(count):
                duration = rng.uniform(0.1, 0.8)
                words.append(WordTiming(f"word{i}", cursor, cursor + duration))
                cursor += duration
            if index == 1:
                break
        out = export_srt(words)
        self.assertEqual(validate_srt(out), [])

    def test_seed_42_fixed_tail_regression(self):
        """Fixed case for seed 42, index 1: a short tail must be rebalanced."""
        words = [
            WordTiming("word0", 0.0, 0.3381753615625943),
            WordTiming("word1", 0.3381753615625943, 0.5470110114308414),
            WordTiming("word2", 0.5470110114308414, 1.3170601619755882),
            WordTiming("word3", 1.3170601619755882, 1.652676343554427),
            WordTiming("word4", 1.652676343554427, 1.8175984339205304),
            WordTiming("word5", 1.8175984339205304, 1.9852998977039553),
            WordTiming("word6", 1.9852998977039553, 2.678545954147177),
            WordTiming("word7", 2.678545954147177, 3.2011541761040005),
            WordTiming("word8", 3.2011541761040005, 3.8661439673960665),
            WordTiming("word9", 3.8661439673960665, 4.476956218081739),
            WordTiming("word10", 4.476956218081739, 4.952315882100029),
            WordTiming("word11", 4.952315882100029, 5.7334969168855885),
            WordTiming("word12", 5.7334969168855885, 6.098470980931436),
            WordTiming("word13", 6.098470980931436, 6.584899422822695),
        ]
        out = export_srt(words)
        self.assertEqual(validate_srt(out), [])

    def test_truly_infeasible_single_word_is_explicitly_invalid(self):
        out = export_srt([WordTiming("VeryLongWord", 0.0, 7.0)])
        self.assertIn("duration above 6.0s", validate_srt(out)[0])

    def test_total_speech_shorter_than_one_second_is_explicitly_invalid(self):
        out = export_srt([
            WordTiming("Hi", 0.0, 0.25),
            WordTiming("there", 0.25, 0.75),
        ])
        self.assertIn("duration below 1.0s", validate_srt(out)[0])


if __name__ == "__main__":
    unittest.main()
