import math
import re
import subprocess
import tempfile
import unittest
import wave
from array import array

from gf2.models import Camera, Visual, VisualKind
from gf2.narrate import narrate_plan
from gf2.render import RenderError, RenderSettings, probe, render_documentary
from gf2.store import ProjectStore
from gf2.subtitles import (
    _pieces,
    _srt_ts,
    build_cues,
    wrap_lines,
    write_srt,
)
from tests.test_v2_foundation import good_plan

SETTINGS = RenderSettings(width=640, height=360, fps=30, crf=30, preset="ultrafast")


class ToneEngine:
    name = "tone"

    def synthesize(self, text, out):
        rate = 24000
        frames = int(len(text.split()) * 0.6 * rate)
        data = array("h", (int(9000 * math.sin(2 * math.pi * 220 * i / rate))
                           for i in range(frames)))
        with wave.open(str(out), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(data.tobytes())


def make_png(path, color):
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         f"color=c={color}:s=1280x720", "-frames:v", "1", str(path)],
        check=True,
    )


def prepare(tmp):
    store = ProjectStore(tmp)
    refs = ["map:world", "img-a", "img-b", "map:region", "img-c"]
    colors = ["red", "blue", "green", "orange", "purple"]
    assets = {}
    for ref, color in zip(refs, colors):
        p = store.path("assets", ref.replace(":", "_") + ".png")
        make_png(p, color)
        assets[ref] = str(p.relative_to(store.root))
    store.write_json("assets.json", assets)
    timed = narrate_plan(store, good_plan(), ToneEngine(), pause=0.4)
    return store, timed


def luma(path, t):
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1",
         "-vf", "signalstats,metadata=print:file=-", "-f", "null", "-"],
        capture_output=True, text=True, check=True,
    )
    m = re.search(r"YAVG=([0-9.]+)", proc.stdout)
    assert m, proc.stdout[-200:]
    return float(m.group(1))


class SubtitleTests(unittest.TestCase):
    def test_cues_cover_all_words_in_order_inside_scene_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, timed = prepare(tmp)
            audio = store.read_json("timing.json")["scene_audio_s"]
            cues = build_cues(timed, audio)
            words = " ".join(" ".join(c.text.split()) for c in cues)
            expect = " ".join(" ".join(sc.narration.split()) for sc in timed.scenes)
            self.assertEqual(words, expect)
            prev_end = 0.0
            for c in cues:
                self.assertGreaterEqual(c.start, prev_end - 1e-9)
                self.assertGreater(c.end, c.start)
                prev_end = c.end
            start = 0.0
            for sc in timed.scenes:
                inside = [c for c in cues if start - 1e-9 <= c.start < start + sc.visual_seconds]
                self.assertTrue(inside)
                self.assertLessEqual(inside[-1].end, start + audio[sc.id] + 1e-6)
                start += sc.visual_seconds
            for c in cues:
                for line in c.text.split("\n"):
                    self.assertLessEqual(len(line), 50)

    def test_long_sentence_split_and_wrap(self):
        sentence = " ".join(["geography"] * 30)
        parts = _pieces(sentence)
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(p) <= 84 for p in parts))
        wrapped = wrap_lines("alpha bravo charlie delta echo foxtrot golf hotel india")
        lines = wrapped.split("\n")
        self.assertEqual(len(lines), 2)
        self.assertTrue(all(len(x) <= 42 for x in lines))

    def test_srt_format(self):
        self.assertEqual(_srt_ts(3661.5), "01:01:01,500")
        with tempfile.TemporaryDirectory() as tmp:
            store, timed = prepare(tmp)
            cues = build_cues(timed, store.read_json("timing.json")["scene_audio_s"])
            p = store.path("t.srt")
            write_srt(p, cues)
            text = p.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("1\n00:00:00,000 --> "))


class RenderTests(unittest.TestCase):
    def test_full_render_and_resume_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, timed = prepare(tmp)
            out = render_documentary(store, timed, SETTINGS)
            info = probe(out)
            kinds = {x["codec_type"] for x in info["streams"]}
            self.assertEqual(kinds, {"video", "audio"})
            audio = [x for x in info["streams"] if x["codec_type"] == "audio"][0]
            self.assertEqual(audio["sample_rate"], "48000")
            self.assertEqual(audio["channels"], 2)
            total = store.read_json("timing.json")["total_s"]
            self.assertAlmostEqual(float(info["format"]["duration"]), total, delta=0.3)
            report = store.read_json("render_report.json")
            self.assertEqual(report["clips_reused"], 0)
            self.assertEqual(report["clips_total"], 5)
            self.assertGreater(luma(out, 2.0), 25)
            self.assertGreater(luma(out, total - 3.0), 25)
            self.assertTrue(store.exists("subs.srt"))
            self.assertIn("img-a", store.read_json("credits.json"))
            render_documentary(store, timed, SETTINGS)
            again = store.read_json("render_report.json")
            self.assertEqual(again["clips_reused"], again["clips_total"])

    def test_missing_asset_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, timed = prepare(tmp)
            mapping = store.read_json("assets.json")
            del mapping["img-b"]
            store.write_json("assets.json", mapping)
            with self.assertRaises(RenderError) as ctx:
                render_documentary(store, timed, SETTINGS)
            self.assertIn("img-b", str(ctx.exception))

    def test_video_visual_not_supported(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, timed = prepare(tmp)
            timed.scenes[0].visuals[1] = Visual(
                VisualKind.VIDEO, "clip-x", timed.scenes[0].visuals[1].seconds,
                Camera.STATIC, credit="Z, CC0-1.0")
            with self.assertRaises(RenderError) as ctx:
                render_documentary(store, timed, SETTINGS)
            self.assertIn("not supported", str(ctx.exception))

    def test_missing_narration_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, timed = prepare(tmp)
            (store.root / "narration.wav").unlink()
            with self.assertRaises(RenderError):
                render_documentary(store, timed, SETTINGS)


if __name__ == "__main__":
    unittest.main()
