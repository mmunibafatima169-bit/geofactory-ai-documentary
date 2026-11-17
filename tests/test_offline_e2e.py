"""Offline end-to-end integration test for the documentary pipeline.

Tests: ledger -> planner -> silent TTS -> timeline -> scene timings
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
import shutil

from geofactory.core.database import Database
from geofactory.core.config import FactoryConfig
from geofactory.core.jobs import create_job
from geofactory.agents.research_agent import import_ledger_data
from geofactory.studio.documentary_planner import run_documentary_plan

from geofactory.timeline.models import WordTiming, Cue
from geofactory.timeline.builder import build_timeline, ScenePlan
from geofactory.tts import get_engine


class TestOfflineE2E(unittest.TestCase):
    """End-to-end test without external dependencies."""

    def setUp(self):
        self.fixture_path = Path(__file__).parent / "fixtures" / "singapore_ledger.json"
        self.assertTrue(self.fixture_path.exists(), "singapore_ledger.json fixture not found")

    def test_ledger_to_timeline(self):
        """Test full flow: ledger -> planner -> silent TTS -> timeline."""
        # 1. Load ledger
        with open(self.fixture_path, 'r') as f:
            ledger = json.load(f)
        
        claims = ledger.get("claims", [])
        self.assertGreater(len(claims), 0, "Ledger should have claims")
        
        # 2. Simulate documentary planner output (smoke profile)
        # This mimics what the planner produces for smoke profile
        narration_text = (
            "Singapore is a city state in Southeast Asia. "
            "It was founded in 1819 by Stamford Raffles. "
            "Today it has a population of 5.6 million people. "
            "The GDP per capita is over 82000 dollars. "
            "Singapore has no natural resources but became wealthy through trade."
        )
        
        # 3. Generate silent TTS with word timings
        silent_engine = get_engine("silent-test")
        with tempfile.TemporaryDirectory() as tmpdir:
            wav_path = Path(tmpdir) / "narration.wav"
            tts_result = silent_engine.synthesize(narration_text, wav_path)
            
            self.assertTrue(wav_path.exists())
            self.assertIsNotNone(tts_result.word_timings)
            self.assertGreater(len(tts_result.word_timings), 0)
            self.assertTrue(tts_result.timings_estimated)
            
            word_timings = tts_result.word_timings
            total_duration = tts_result.duration_s
            
            # 4. Build timeline from narration
            plans = [
                ScenePlan("intro", "Singapore is a city state in Southeast Asia", [
                    Cue("map_zoom_sg", "map_zoom", "Singapore"),
                ]),
                ScenePlan("history", "It was founded in 1819 by Stamford Raffles", [
                    Cue("lower_third_1819", "lower_third", "1819"),
                ]),
                ScenePlan("modern", "Today it has a population of 5.6 million people", [
                    Cue("chart_population", "visual_change", "population"),
                ]),
                ScenePlan("economy", "The GDP per capita is over 82000 dollars", [
                    Cue("chart_gdp", "visual_change", "GDP"),
                ]),
                ScenePlan("conclusion", "Singapore has no natural resources but became wealthy through trade", []),
            ]
            
            scenes = build_timeline(plans, total_duration, word_timings=word_timings)
            
            # 5. Validate timeline
            self.assertEqual(len(scenes), 5)
            
            # Check no gaps/overlaps
            for i in range(len(scenes) - 1):
                curr = scenes[i]
                next_scene = scenes[i + 1]
                gap = next_scene.start_s - curr.end_s
                self.assertAlmostEqual(gap, 0.0, places=2, 
                    msg=f"Gap between {curr.scene_id} and {next_scene.scene_id}: {gap}s")
            
            # Check last scene ends at total_duration
            self.assertAlmostEqual(scenes[-1].end_s, total_duration, places=1)
            
            # Check cues assigned to correct scenes
            cue_counts = [len(s.cues) for s in scenes]
            self.assertEqual(cue_counts[0], 1)  # intro has map_zoom
            self.assertEqual(cue_counts[1], 1)  # history has lower_third
            self.assertEqual(cue_counts[2], 1)  # modern has chart
            self.assertEqual(cue_counts[3], 1)  # economy has chart
            self.assertEqual(cue_counts[4], 0)  # conclusion has none
            
            # Check each scene has words
            for scene in scenes:
                self.assertGreater(len(scene.words), 0, f"Scene {scene.scene_id} has no words")
                self.assertEqual(scene.start_s, scene.words[0].start_s)
                self.assertEqual(scene.end_s, scene.words[-1].end_s)
            
            # Check scene order matches narration
            self.assertEqual(scenes[0].scene_id, "intro")
            self.assertEqual(scenes[1].scene_id, "history")
            self.assertEqual(scenes[2].scene_id, "modern")
            self.assertEqual(scenes[3].scene_id, "economy")
            self.assertEqual(scenes[4].scene_id, "conclusion")

    def test_ledger_fixture_structure(self):
        """Verify the ledger fixture has expected structure."""
        with open(self.fixture_path, 'r') as f:
            ledger = json.load(f)
        
        self.assertIn("claims", ledger)
        self.assertIsInstance(ledger["claims"], list)
        self.assertGreater(len(ledger["claims"]), 0)
        
        for claim in ledger["claims"]:
            self.assertIn("id", claim)
            self.assertIn("text", claim)
            self.assertIn("source_ids", claim)

    def test_real_run_documentary_plan_from_fixture(self):
        """Call run_documentary_plan on the Singapore narration fixture."""
        temp_dir = tempfile.mkdtemp()
        try:
            db_path = Path(temp_dir) / "test.sqlite3"
            db = Database(db_path)
            db.initialize()
            config = FactoryConfig(
                root=Path(temp_dir),
                database_path=db_path,
                output_dir=Path(temp_dir) / "output",
                ffmpeg="ffmpeg",
                ffprobe="ffprobe",
                width=1920,
                height=1080,
            )
            job = create_job(
                db,
                "Singapore",
                "How did Singapore develop?",
                config.output_dir,
                idempotency_key="offline-e2e-singapore",
            )
            job_id = job["id"]
            package_dir = Path(job["output_dir"])
            package_dir.mkdir(parents=True, exist_ok=True)

            fixture_script = Path(__file__).parent / "fixtures" / "singapore_script.md"
            (package_dir / "script.md").write_text(
                fixture_script.read_text(encoding="utf-8"), encoding="utf-8"
            )
            ledger = json.loads(self.fixture_path.read_text(encoding="utf-8"))
            import_ledger_data(db, job_id, ledger)

            plan = run_documentary_plan(
                db, job_id, config, 60.0, profile="smoke"
            )
            self.assertGreaterEqual(len(plan.scene_manifest.scenes), 2)
            self.assertGreater(plan.total_narration_words, 0)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_silent_tts_word_timings_monotonic(self):
        """Verify silent TTS produces monotonic word timings."""
        engine = get_engine("silent-test")
        with tempfile.TemporaryDirectory() as tmpdir:
            wav_path = Path(tmpdir) / "test.wav"
            result = engine.synthesize("Test narration for monotonic check", wav_path)
            
            timings = result.word_timings
            self.assertIsNotNone(timings)
            
            for i in range(1, len(timings)):
                self.assertGreaterEqual(
                    timings[i].start_s, timings[i-1].end_s - 1e-9,
                    f"Word {i} start {timings[i].start_s} < prev end {timings[i-1].end_s}"
                )
                self.assertLessEqual(
                    timings[i].start_s, timings[i].end_s,
                    f"Word {i} start > end"
                )

    def test_timeline_duration_matches_tts(self):
        """Verify timeline total duration matches TTS duration."""
        engine = get_engine("silent-test")
        with tempfile.TemporaryDirectory() as tmpdir:
            wav_path = Path(tmpdir) / "test.wav"
            text = "This is a test narration for duration matching."
            result = engine.synthesize(text, wav_path)
            
            plans = [
                ScenePlan("s1", "This is a test", []),
                ScenePlan("s2", "narration for duration matching", []),
            ]
            
            scenes = build_timeline(plans, result.duration_s, word_timings=result.word_timings)
            
            # Last scene should end at TTS duration
            self.assertAlmostEqual(scenes[-1].end_s, result.duration_s, places=1)


if __name__ == "__main__":
    unittest.main()
