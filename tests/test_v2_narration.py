import tempfile
import unittest
import wave
from pathlib import Path

from gf2.models import Camera, DocumentaryPlan, Scene, Visual, VisualKind
from gf2.narrate import narrate_plan
from gf2.store import ProjectStore
from gf2.timing import TimingError, allocate, apply_timing
from gf2.tts import EspeakEngine, KokoroEngine, TTSError
from tests.test_v2_foundation import good_plan


class FakeEngine:
    name = "fake"

    def __init__(self, rate=24000, per_word=0.6, alternate=False):
        self.rate = rate
        self.per_word = per_word
        self.alternate = alternate
        self.calls = 0

    def synthesize(self, text, out):
        self.calls += 1
        rate = self.rate + (1000 if self.alternate and self.calls % 2 == 0 else 0)
        frames = int(len(text.split()) * self.per_word * rate)
        with wave.open(str(out), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(b"\x00\x00" * frames)


def wav_seconds(path):
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / w.getframerate()


class AllocateTests(unittest.TestCase):
    def test_proportional_and_clamped(self):
        got = allocate([1, 10], 8)
        self.assertAlmostEqual(got[0], 2.0)
        self.assertAlmostEqual(got[1], 6.0)
        got = allocate([1, 1, 2], 8)
        self.assertAlmostEqual(sum(got), 8.0)
        self.assertTrue(all(2.0 <= g <= 12.0 for g in got))

    def test_infeasible_raises(self):
        with self.assertRaises(TimingError):
            allocate([1, 1], 1.0)
        with self.assertRaises(TimingError):
            allocate([1, 1], 30.0)
        with self.assertRaises(TimingError):
            allocate([], 5.0)

    def test_apply_timing_reports_needed_visuals(self):
        plan = good_plan()
        secs = {"s1": 40.0, "s2": 5.0, "s3": 5.0}
        with self.assertRaises(TimingError) as ctx:
            apply_timing(plan, secs, 0.4)
        self.assertIn("scene s1", str(ctx.exception))
        self.assertIn("needs", str(ctx.exception))


class NarratePlanTests(unittest.TestCase):
    def test_visuals_cover_audio_and_narration_file(self):
        plan = good_plan()
        with tempfile.TemporaryDirectory() as tmp:
            store = ProjectStore(tmp)
            timed = narrate_plan(store, plan, FakeEngine(), pause=0.4)
            timing = store.read_json("timing.json")
            for sc in timed.scenes:
                expect = timing["scene_audio_s"][sc.id] + 0.4
                self.assertAlmostEqual(sc.visual_seconds, expect, places=4)
            total = wav_seconds(store.path("narration.wav"))
            self.assertAlmostEqual(total, timing["total_s"], delta=0.01)
            self.assertTrue(store.exists("plan_timed.json"))
            self.assertEqual(timed.issues(), [])
            again = DocumentaryPlan.from_dict(store.read_json("plan_timed.json"))
            self.assertEqual(again, timed)

    def test_unsafe_scene_id_rejected(self):
        plan = good_plan()
        plan.scenes[0].id = "../evil"
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(TTSError):
                narrate_plan(ProjectStore(tmp), plan, FakeEngine())

    def test_mixed_sample_rates_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(TTSError):
                narrate_plan(ProjectStore(tmp), good_plan(), FakeEngine(alternate=True))

    def test_too_long_narration_raises_with_guidance(self):
        plan = good_plan()
        plan.scenes[1].narration = " ".join(["word"] * 60)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(TimingError) as ctx:
                narrate_plan(ProjectStore(tmp), plan, FakeEngine())
        self.assertIn("scene s2", str(ctx.exception))


class EngineTests(unittest.TestCase):
    def test_kokoro_missing_files_raises(self):
        eng = KokoroEngine(model_path="/nonexistent/m.onnx", voices_path="/nonexistent/v.bin")
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(TTSError):
                eng.synthesize("Hello world.", Path(tmp) / "x.wav")

    def test_real_espeak_makes_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "e.wav"
            EspeakEngine().synthesize("Geography decides the fate of nations.", out)
            self.assertGreater(wav_seconds(out), 0.8)

    def test_real_espeak_through_narrate_plan(self):
        plan = DocumentaryPlan(
            title="Test", central_question="Why?",
            scenes=[Scene("a1", "cold_open",
                          "Geography decides the fate of many nations around the world today.",
                          [Visual(VisualKind.MAP, "map:w", 3.0, Camera.ZOOM_IN),
                           Visual(VisualKind.PHOTO, "p1", 3.0, credit="X, CC0-1.0")]),
                    Scene("a2", "conclusion",
                          "That is why borders and rivers still matter so much to everyone.",
                          [Visual(VisualKind.PHOTO, "p2", 3.0, credit="Y, CC0-1.0"),
                           Visual(VisualKind.MAP, "map:r", 3.0)])])
        with tempfile.TemporaryDirectory() as tmp:
            store = ProjectStore(tmp)
            timed = narrate_plan(store, plan, EspeakEngine())
            self.assertEqual(timed.issues(), [])
            self.assertGreater(wav_seconds(store.path("narration.wav")), 3.0)


if __name__ == "__main__":
    unittest.main()
