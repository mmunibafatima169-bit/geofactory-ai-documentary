import tempfile
import unittest

from gf2.deps import MissingDependency, require_tools
from gf2.models import (
    Camera,
    DocumentaryPlan,
    PlanError,
    Scene,
    Visual,
    VisualKind,
)
from gf2.pipeline import Pipeline, Stage
from gf2.store import ProjectStore


def photo(ref, seconds=5.0, credit="Jane Doe, CC-BY-4.0"):
    return Visual(VisualKind.PHOTO, ref, seconds, Camera.ZOOM_IN, credit=credit)


def good_plan():
    return DocumentaryPlan(
        title="Why Is This Strait So Important?",
        central_question="Why does one narrow strait matter to the world?",
        scenes=[
            Scene("s1", "cold_open", "A fifth of the world's oil passes here.",
                  [Visual(VisualKind.MAP, "map:world", 4.0, Camera.ZOOM_IN),
                   photo("img-a")]),
            Scene("s2", "context", "The strait is only a few miles wide.",
                  [photo("img-b"), Visual(VisualKind.MAP, "map:region", 5.0)]),
            Scene("s3", "conclusion", "That is why geography decides so much.",
                  [photo("img-c")]),
        ],
    )


class PlanTests(unittest.TestCase):
    def test_good_plan_has_no_issues(self):
        self.assertEqual(good_plan().issues(), [])
        good_plan().ensure_valid()

    def test_roundtrip(self):
        plan = good_plan()
        again = DocumentaryPlan.from_dict(plan.to_dict())
        self.assertEqual(plan, again)

    def test_placeholder_detected(self):
        plan = good_plan()
        plan.scenes[1].narration = "TODO write this"
        self.assertTrue(any("placeholder" in i for i in plan.issues()))

    def test_missing_credit_detected(self):
        plan = good_plan()
        plan.scenes[2].visuals[0].credit = ""
        self.assertTrue(any("needs a credit" in i for i in plan.issues()))

    def test_repeat_in_row_and_reuse(self):
        plan = good_plan()
        plan.scenes[1].visuals = [photo("img-b"), photo("img-b")]
        self.assertTrue(any("twice in a row" in i for i in plan.issues()))
        plan = good_plan()
        plan.scenes[2].visuals = [photo("img-a")]
        self.assertTrue(any("reused" in i for i in plan.issues()))

    def test_long_static_visual_rejected(self):
        plan = good_plan()
        plan.scenes[2].visuals[0].seconds = 30.0
        self.assertTrue(any("seconds" in i for i in plan.issues()))

    def test_chapter_order_and_dup_ids(self):
        plan = good_plan()
        plan.scenes[0].chapter = "context"
        plan.scenes[2].id = "s1"
        text = " ".join(plan.issues())
        self.assertIn("cold_open", text)
        self.assertIn("duplicate scene id", text)
        with self.assertRaises(PlanError):
            plan.ensure_valid()

    def test_bad_dict_raises_plan_error(self):
        with self.assertRaises(PlanError):
            DocumentaryPlan.from_dict({"title": "x"})
        with self.assertRaises(PlanError):
            Visual.from_dict({"kind": "nope", "ref": "a", "seconds": 3})


class PipelineTests(unittest.TestCase):
    def test_resume_skips_done_and_reruns_failed(self):
        calls = []
        fail = {"on": True}

        def a(store):
            calls.append("a")

        def b(store):
            calls.append("b")
            if fail["on"]:
                raise RuntimeError("boom")

        pipe = Pipeline([Stage("a", a), Stage("b", b)])
        with tempfile.TemporaryDirectory() as tmp:
            store = ProjectStore(tmp)
            with self.assertRaises(RuntimeError):
                pipe.run(store)
            state = Pipeline.load_state(store)
            self.assertEqual(state["a"]["status"], "done")
            self.assertEqual(state["b"]["status"], "failed")
            self.assertIn("boom", state["b"]["error"])
            fail["on"] = False
            pipe.run(store)
            self.assertEqual(calls, ["a", "b", "b"])
            self.assertEqual(Pipeline.load_state(store)["b"]["status"], "done")
            pipe.run(store, force=("a",))
            self.assertEqual(calls, ["a", "b", "b", "a"])

    def test_duplicate_stage_names_rejected(self):
        with self.assertRaises(ValueError):
            Pipeline([Stage("a", lambda s: None), Stage("a", lambda s: None)])


class StoreAndDepsTests(unittest.TestCase):
    def test_atomic_json_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ProjectStore(tmp)
            store.write_json("x/y.json", {"k": [1, 2]})
            self.assertEqual(store.read_json("x/y.json"), {"k": [1, 2]})
            self.assertFalse(store.exists("x", "y.json.tmp"))

    def test_missing_tool_raises(self):
        with self.assertRaises(MissingDependency):
            require_tools("definitely-not-a-real-tool-xyz")


if __name__ == "__main__":
    unittest.main()
