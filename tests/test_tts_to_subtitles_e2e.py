"""Offline TTS-to-subtitles end-to-end glue test."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from geofactory.subtitles import export_srt, validate_srt
from geofactory.timeline import build_timeline
from geofactory.timeline.builder import ScenePlan
from geofactory.tts import get_engine
from geofactory.tts.chunker import chunk_round_trip_text, chunk_text


class TestTTSToSubtitlesE2E(unittest.TestCase):
    def test_short_script_to_srt_and_timeline_offline(self) -> None:
        script = (
            "Singapore is a city state in Southeast Asia. "
            "Its port links trade across the region."
        )

        chunks = chunk_text(script, max_chars=80)
        self.assertGreater(len(chunks), 0)
        self.assertEqual(chunk_round_trip_text(chunks), script)

        engine = get_engine("silent-test")
        with tempfile.TemporaryDirectory() as tmpdir:
            wav_path = Path(tmpdir) / "narration.wav"
            result = engine.synthesize(" ".join(chunks), wav_path)

            self.assertTrue(wav_path.exists())
            self.assertIsNotNone(
                result.word_timings,
                "adapter lacks word timings: geofactory/tts/silent_adapter.py:36",
            )
            timings = result.word_timings

            srt = export_srt(timings)
            self.assertEqual(validate_srt(srt), [])
            srt_end = timings[-1].end_s
            self.assertLessEqual(abs(srt_end - result.duration_s), 0.5)

            plans = [
                ScenePlan("intro", chunks[0], []),
                ScenePlan("conclusion", chunks[-1], []),
            ]
            scenes = build_timeline(plans, result.duration_s, word_timings=timings)
            self.assertEqual(scenes[-1].end_s, scenes[-1].words[-1].end_s)
            self.assertLessEqual(
                abs(scenes[-1].end_s - result.duration_s),
                0.5,
            )


if __name__ == "__main__":
    unittest.main()
