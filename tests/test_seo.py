from __future__ import annotations

import json
import random
import unittest
from pathlib import Path

from geofactory.seo.generator import (
    generate_metadata,
    format_chapters,
    MAX_DESCRIPTION_BYTES,
    MAX_TAGS_CHARS,
    MAX_TITLE_CHARS,
)
from geofactory.seo.validator import validate_metadata


class TestSeoGenerator(unittest.TestCase):
    def setUp(self):
        ledger_path = Path(__file__).parent / "fixtures" / "singapore_ledger.json"
        self.ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
        self.plan = {
            "topic": "Singapore",
            "question": "How did Singapore transform from a trading port to a global financial hub?",
            "chapters": [
                {"title": "The Question", "start_s": 0},
                {"title": "Geographic Context", "start_s": 12},
                {"title": "Cause", "start_s": 28},
                {"title": "Consequence", "start_s": 45},
                {"title": "Conclusion", "start_s": 60},
            ],
        }

    def test_generate_valid_metadata(self):
        metadata = generate_metadata(self.plan, self.ledger)
        self.assertGreaterEqual(len(metadata["title_candidates"]), 1)
        self.assertEqual(metadata["chapters"][0]["timestamp"], "00:00")
        self.assertGreaterEqual(len(metadata["chapters"]), 3)
        self.assertEqual(validate_metadata(metadata, self.ledger), [])

    def test_description_has_ai_disclosure(self):
        metadata = generate_metadata(self.plan, self.ledger)
        self.assertIn("AI-assisted documentary", metadata["description"])

    def test_description_sources_are_ledger_only(self):
        metadata = generate_metadata(self.plan, self.ledger)
        ledger_urls = {s["url"] for s in self.ledger["sources"]}
        for line in metadata["description"].splitlines():
            if line.startswith("- "):
                found = line.rsplit(": https://", 1)
                if len(found) == 2:
                    self.assertIn("https://" + found[1], ledger_urls)

    def test_deterministic_output(self):
        first = generate_metadata(self.plan, self.ledger)
        second = generate_metadata(self.plan, self.ledger)
        self.assertEqual(first, second)

    def test_title_edge_at_limit(self):
        metadata = {"title_candidates": ["x" * MAX_TITLE_CHARS],
                    "description": "", "tags": [], "chapters": [
                        {"title": "A", "start_s": 0, "timestamp": "00:00"},
                        {"title": "B", "start_s": 10, "timestamp": "00:10"},
                        {"title": "C", "start_s": 20, "timestamp": "00:20"},
                    ]}
        self.assertEqual(validate_metadata(metadata), [])

    def test_title_one_over_limit(self):
        metadata = {"title_candidates": ["x" * (MAX_TITLE_CHARS + 1)],
                    "description": "", "tags": [], "chapters": [
                        {"title": "A", "start_s": 0, "timestamp": "00:00"},
                        {"title": "B", "start_s": 10, "timestamp": "00:10"},
                        {"title": "C", "start_s": 20, "timestamp": "00:20"},
                    ]}
        self.assertTrue(any("Title exceeds" in e for e in validate_metadata(metadata)))

    def test_description_edge_at_limit(self):
        metadata = {"title_candidates": ["Title"], "description": "x" * MAX_DESCRIPTION_BYTES,
                    "tags": [], "chapters": [
                        {"title": "A", "start_s": 0, "timestamp": "00:00"},
                        {"title": "B", "start_s": 10, "timestamp": "00:10"},
                        {"title": "C", "start_s": 20, "timestamp": "00:20"},
                    ]}
        self.assertEqual(validate_metadata(metadata), [])

    def test_description_one_over_limit(self):
        metadata = {"title_candidates": ["Title"], "description": "x" * (MAX_DESCRIPTION_BYTES + 1),
                    "tags": [], "chapters": [
                        {"title": "A", "start_s": 0, "timestamp": "00:00"},
                        {"title": "B", "start_s": 10, "timestamp": "00:10"},
                        {"title": "C", "start_s": 20, "timestamp": "00:20"},
                    ]}
        self.assertTrue(any("Description exceeds" in e for e in validate_metadata(metadata)))

    def test_tags_edge_at_limit(self):
        tags = ["x" * (MAX_TAGS_CHARS - 2), "y"]
        metadata = {"title_candidates": ["Title"], "description": "", "tags": tags,
                    "chapters": [
                        {"title": "A", "start_s": 0, "timestamp": "00:00"},
                        {"title": "B", "start_s": 10, "timestamp": "00:10"},
                        {"title": "C", "start_s": 20, "timestamp": "00:20"},
                    ]}
        self.assertEqual(validate_metadata(metadata), [])

    def test_tags_one_over_limit(self):
        tags = ["x" * MAX_TAGS_CHARS, "y"]
        metadata = {"title_candidates": ["Title"], "description": "", "tags": tags,
                    "chapters": [
                        {"title": "A", "start_s": 0, "timestamp": "00:00"},
                        {"title": "B", "start_s": 10, "timestamp": "00:10"},
                        {"title": "C", "start_s": 20, "timestamp": "00:20"},
                    ]}
        self.assertTrue(any("Tags exceed" in e for e in validate_metadata(metadata)))

    def test_chapter_format(self):
        chapters = format_chapters([
            {"title": "Start", "start_s": 0},
            {"title": "Later", "start_s": 65},
        ])
        self.assertEqual(chapters[0]["timestamp"], "00:00")
        self.assertEqual(chapters[1]["timestamp"], "01:05")

    def test_chapters_first_not_zero(self):
        metadata = {"title_candidates": ["Title"], "description": "", "tags": [],
                    "chapters": [
                        {"title": "A", "start_s": 2, "timestamp": "00:02"},
                        {"title": "B", "start_s": 12, "timestamp": "00:12"},
                        {"title": "C", "start_s": 22, "timestamp": "00:22"},
                    ]}
        self.assertTrue(any("First chapter" in e for e in validate_metadata(metadata)))

    def test_chapters_too_close(self):
        metadata = {"title_candidates": ["Title"], "description": "", "tags": [],
                    "chapters": [
                        {"title": "A", "start_s": 0, "timestamp": "00:00"},
                        {"title": "B", "start_s": 9, "timestamp": "00:09"},
                        {"title": "C", "start_s": 18, "timestamp": "00:18"},
                    ]}
        self.assertTrue(any("10 seconds" in e for e in validate_metadata(metadata)))

    def test_ledger_number_in_title_allowed(self):
        metadata = {"title_candidates": ["Singapore 1819"], "description": "", "tags": [],
                    "chapters": [
                        {"title": "A", "start_s": 0, "timestamp": "00:00"},
                        {"title": "B", "start_s": 10, "timestamp": "00:10"},
                        {"title": "C", "start_s": 20, "timestamp": "00:20"},
                    ]}
        # 1819 appears in a ledger claim and therefore is allowed.
        self.assertEqual(validate_metadata(metadata, self.ledger), [])

    def test_foreign_claim_number_in_title_flagged(self):
        metadata = {"title_candidates": ["Singapore 9999"], "description": "", "tags": [],
                    "chapters": [
                        {"title": "A", "start_s": 0, "timestamp": "00:00"},
                        {"title": "B", "start_s": 10, "timestamp": "00:10"},
                        {"title": "C", "start_s": 20, "timestamp": "00:20"},
                    ]}
        errors = validate_metadata(metadata, self.ledger)
        self.assertTrue(any("ledger" in e for e in errors))

    def test_description_foreign_url_flagged(self):
        metadata = {"title_candidates": ["Singapore"], "description": "Source: https://example.com/fake",
                    "tags": [],
                    "chapters": [
                        {"title": "A", "start_s": 0, "timestamp": "00:00"},
                        {"title": "B", "start_s": 10, "timestamp": "00:10"},
                        {"title": "C", "start_s": 20, "timestamp": "00:20"},
                    ]}
        errors = validate_metadata(metadata, self.ledger)
        self.assertTrue(any("outside ledger" in e for e in errors))

    def test_missing_title(self):
        metadata = {"title_candidates": [], "description": "", "tags": [],
                    "chapters": []}
        errors = validate_metadata(metadata)
        self.assertIn("At least one title candidate is required", errors)

    def test_invalid_timestamp_format(self):
        metadata = {"title_candidates": ["Title"], "description": "", "tags": [],
                    "chapters": [
                        {"title": "A", "start_s": 0, "timestamp": "0:00"},
                        {"title": "B", "start_s": 10, "timestamp": "bad"},
                        {"title": "C", "start_s": 20, "timestamp": "00:20"},
                    ]}
        # Regex accepts 0:00, but "bad" must fail.
        self.assertTrue(any("Invalid chapter timestamp" in e for e in validate_metadata(metadata)))

    def test_seeded_determinism_many_plans(self):
        rng = random.Random(42)
        for _ in range(20):
            plan = dict(self.plan)
            plan["topic"] = f"Country {rng.randint(1, 100)}"
            first = generate_metadata(plan, self.ledger)
            second = generate_metadata(plan, self.ledger)
            self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
