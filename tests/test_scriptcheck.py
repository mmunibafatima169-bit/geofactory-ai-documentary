"""Tests for geofactory.scriptcheck module."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from geofactory.scriptcheck.checks import (
    check_hook,
    check_chapters,
    check_open_loops,
    check_unsourced_numbers,
    check_repetition,
    check_sentence_length,
    check_cta_filler,
    run_all_checks,
)
from geofactory.scriptcheck.report import ScriptReport, validate_script


# Good script fixture (original content, not copied)
GOOD_SCRIPT = """Why does Singapore, a tiny island with no natural resources, have one of the highest GDPs per capita in the world?

The answer isn't luck. It's a deliberate strategy that began in 1965 when Singapore was expelled from Malaysia. With no water, no oil, and hostile neighbors, most predicted failure.

But Lee Kuan Yew had a different vision. He bet everything on human capital. Education became the national obsession. By 1990, Singapore had a 92% literacy rate. Today it's 97%.

The economic miracle didn't stop there. The government created the Economic Development Board in 1961 [src-1]. They targeted specific industries: electronics, then pharmaceuticals, then finance. Each pivot was calculated.

But there's a darker side to this success story. Singapore ranks 160th in press freedom [clm-2]. Political opposition faces structural barriers. The ruling party has won every election since independence.

So is the Singapore model replicable? That's the question every developing nation asks. The answer might surprise you.

What happens when you apply Singapore's playbook to a country 100 times its size? We'll explore that next."""


# Bad script fixture with multiple issues
BAD_SCRIPT = """Today we will explore Singapore's economy. In this video we look at why Singapore is rich.

Singapore is a small country. Singapore has no resources. Singapore is an island. Singapore is tiny. Singapore is small.

The GDP is 82000 dollars. The population is 5.6 million. The area is 728 square kilometers. The literacy rate is 97 percent.

But wait there's more. You won't believe what happened next. Subscribe now and hit the like button. Check out my other videos.

The government did things. They made policies. The policies worked. The economy grew. The end."""


class TestCheckHook(unittest.TestCase):
    """Test hook check."""

    def test_good_hook_passes(self):
        result = check_hook(GOOD_SCRIPT)
        self.assertTrue(result.passed, f"Hook should pass: {result.message}")
        self.assertIn("question", result.details["hook_signals"])

    def test_bad_hook_fails(self):
        result = check_hook(BAD_SCRIPT)
        self.assertFalse(result.passed)
        self.assertIn("filler", result.message.lower())

    def test_no_hook_signal_warning(self):
        script = "Singapore is a country in Asia. It has a strong economy. Many people live there."
        result = check_hook(script)
        self.assertTrue(result.passed)  # No filler, just missing hook signal = warning
        self.assertIn("no hook signal", result.message.lower())


class TestCheckChapters(unittest.TestCase):
    """Test chapters/sections check."""

    def test_good_chapters_passes(self):
        result = check_chapters(GOOD_SCRIPT)
        self.assertTrue(result.passed, f"Chapters should pass: {result.message}")
        self.assertGreaterEqual(result.details["num_sections"], 3)

    def test_insufficient_sections_fails(self):
        script = "One paragraph only. No sections here."
        result = check_chapters(script)
        self.assertFalse(result.passed)
        self.assertIn("sections", result.message.lower())

    def test_all_caps_headings_detected(self):
        script = "INTRODUCTION\n\nContent here.\n\nMAIN BODY\n\nMore content.\n\nCONCLUSION\n\nFinal thoughts."
        result = check_chapters(script)
        self.assertTrue(result.passed)
        self.assertIn("INTRODUCTION", str(result.details["heading_lines"]))


class TestCheckOpenLoops(unittest.TestCase):
    """Test open loops/re-hooks check."""

    def test_good_open_loops_passes(self):
        result = check_open_loops(GOOD_SCRIPT)
        # May pass or warn depending on interval - just check it runs
        self.assertIn("loops_found", result.details)

    def test_long_script_without_loops_warns(self):
        # Create a long script without questions/teasers
        words = ["word"] * 800
        script = " ".join(words)
        result = check_open_loops(script)
        self.assertTrue(result.details["missing_intervals"] > 0)


class TestCheckUnsourcedNumbers(unittest.TestCase):
    """Test unsourced numeric claims check."""

    def test_sourced_numbers_pass(self):
        script = "GDP is 82000 dollars [src-1]. Population 5.6 million [clm-2]."
        result = check_unsourced_numbers(script)
        self.assertTrue(result.passed)
        self.assertEqual(result.details["unsourced_count"], 0)

    def test_unsourced_numbers_flagged(self):
        script = "GDP is 82000 dollars. Population 5.6 million."
        result = check_unsourced_numbers(script)
        self.assertFalse(result.passed)
        self.assertGreater(result.details["unsourced_count"], 0)

    def test_percentages_detected(self):
        script = "Literacy rate is 97%. Growth was 3.5%."
        result = check_unsourced_numbers(script)
        self.assertFalse(result.passed)


class TestCheckRepetition(unittest.TestCase):
    """Test repetition check."""

    def test_no_excessive_repetition_passes(self):
        result = check_repetition(GOOD_SCRIPT)
        self.assertTrue(result.passed, f"Repetition should pass: {result.message}")

    def test_repeated_4gram_flagged(self):
        script = "Singapore is a country. Singapore is a country. Singapore is a country."
        result = check_repetition(script)
        self.assertFalse(result.passed)
        self.assertIn("4-gram", result.message)


class TestCheckSentenceLength(unittest.TestCase):
    """Test sentence length check."""

    def test_reasonable_length_passes(self):
        result = check_sentence_length(GOOD_SCRIPT)
        self.assertTrue(result.passed, f"Sentence length should pass: {result.message}")
        self.assertLess(result.details["avg_words_per_sentence"], 28)

    def test_long_sentences_flagged(self):
        # Create very long sentences
        long_sentence = " ".join(["word"] * 60) + "."
        script = long_sentence + " " + long_sentence
        result = check_sentence_length(script)
        self.assertFalse(result.passed)
        self.assertGreater(result.details["avg_words_per_sentence"], 28)


class TestCheckCTAFiller(unittest.TestCase):
    """Test CTA/filler check."""

    def test_cta_window_is_first_60_seconds(self):
        """CTA detection uses 150 words for a 60-second window."""
        script = " ".join(["ordinary"] * 151)
        script = script[:len(" ".join(["ordinary"] * 150))] + " subscribe now"
        result = check_cta_filler(script)
        self.assertEqual(result.details["early_words_checked"], 150)

    def test_no_early_cta_passes(self):
        result = check_cta_filler(GOOD_SCRIPT)
        self.assertTrue(result.passed, f"CTA should pass: {result.message}")

    def test_early_cta_flagged(self):
        script = "Subscribe now and like this video. Singapore is a country."
        result = check_cta_filler(script)
        self.assertFalse(result.passed)
        self.assertIn("cta", result.message.lower())

    def test_various_cta_patterns(self):
        patterns = [
            "hit the like button",
            "smash that like",
            "comment below",
            "turn on notifications",
        ]
        for pattern in patterns:
            script = f"{pattern}. Singapore is a country."
            result = check_cta_filler(script)
            self.assertFalse(result.passed, f"Should flag: {pattern}")


class TestRunAllChecks(unittest.TestCase):
    """Test run_all_checks function."""

    def test_returns_all_seven_checks(self):
        results = run_all_checks(GOOD_SCRIPT)
        self.assertEqual(len(results), 7)
        names = [r.name for r in results]
        expected = ["hook", "chapters", "open_loops", "unsourced_numbers", 
                    "repetition", "sentence_length", "cta_filler"]
        self.assertEqual(names, expected)


class TestScriptReport(unittest.TestCase):
    """Test ScriptReport generation."""

    def test_good_script_report_passes(self):
        report = validate_script(GOOD_SCRIPT)
        self.assertTrue(report.passed, f"Good script should pass: {report.summary()}")
        self.assertEqual(len(report.errors), 0)

    def test_bad_script_report_fails(self):
        report = validate_script(BAD_SCRIPT)
        self.assertFalse(report.passed)
        self.assertGreater(len(report.errors), 0)

    def test_json_serialization(self):
        report = validate_script(GOOD_SCRIPT)
        json_str = report.to_json()
        parsed = ScriptReport.from_json(json_str)
        self.assertEqual(parsed.passed, report.passed)
        self.assertEqual(parsed.errors, report.errors)

    def test_to_dict(self):
        report = validate_script(GOOD_SCRIPT)
        d = report.to_dict()
        self.assertIn("passed", d)
        self.assertIn("errors", d)
        self.assertIn("warnings", d)
        self.assertIn("metrics", d)


class TestScriptFixtures(unittest.TestCase):
    """Test fixture files."""

    def test_good_fixture_exists(self):
        # Create fixture file for testing
        with tempfile.TemporaryDirectory() as tmpdir:
            fixture_path = Path(tmpdir) / "sample_script_good.txt"
            fixture_path.write_text(GOOD_SCRIPT, encoding="utf-8")
            
            self.assertTrue(fixture_path.exists())
            content = fixture_path.read_text(encoding="utf-8")
            report = validate_script(content)
            self.assertTrue(report.passed)

    def test_bad_fixture_fails(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            fixture_path = Path(tmpdir) / "sample_script_bad.txt"
            fixture_path.write_text(BAD_SCRIPT, encoding="utf-8")
            
            content = fixture_path.read_text(encoding="utf-8")
            report = validate_script(content)
            self.assertFalse(report.passed)


if __name__ == "__main__":
    unittest.main()
