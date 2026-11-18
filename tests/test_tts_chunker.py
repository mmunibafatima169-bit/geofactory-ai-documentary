"""Tests for the offline TTS chunker and UNVERIFIED pronunciation lexicon."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from geofactory.tts.chunker import (
    MAX_CHARS,
    chunk_round_trip_text,
    chunk_text,
    split_sentences,
)
from geofactory.tts.pronunciation import apply_pronunciation, load_lexicon


class TestTTSChunker(unittest.TestCase):
    def test_default_limit(self):
        self.assertEqual(MAX_CHARS, 400)

    def test_basic_sentences(self):
        text = "Opening fact. Then a second fact! Finally, a question?"
        self.assertEqual(
            split_sentences(text),
            ["Opening fact.", "Then a second fact!", "Finally, a question?"],
        )

    def test_abbreviation_dr(self):
        self.assertEqual(split_sentences("Dr. Lee arrived. He spoke."), ["Dr. Lee arrived.", "He spoke."])

    def test_abbreviation_st(self):
        self.assertEqual(split_sentences("St. Louis is a city. It is growing."), ["St. Louis is a city.", "It is growing."])

    def test_abbreviation_us(self):
        self.assertEqual(split_sentences("The U.S. project began. It continues."), ["The U.S. project began.", "It continues."])

    def test_abbreviation_am(self):
        self.assertEqual(split_sentences("Meet at 9 a.m. Then leave."), ["Meet at 9 a.m.", "Then leave."])

    def test_year_not_split(self):
        self.assertEqual(split_sentences("In 1965, growth began. Next came 2000."), ["In 1965, growth began.", "Next came 2000."])

    def test_decimal_not_split(self):
        self.assertEqual(split_sentences("The value is 3.14 metres. Then 2.0."), ["The value is 3.14 metres.", "Then 2.0."])

    def test_empty_text(self):
        self.assertEqual(chunk_text("   "), [])

    def test_sentence_at_limit(self):
        sentence = "A" * 400
        chunks = chunk_text(sentence)
        self.assertEqual(len(chunks), 1)
        self.assertLessEqual(len(chunks[0]), 400)

    def test_comma_boundary_for_long_sentence(self):
        text = "This is a long sentence, with several useful parts, and a final clause."
        chunks = chunk_text(text, max_chars=35)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) <= 35 for chunk in chunks))

    def test_multiple_sentences_pack(self):
        chunks = chunk_text("A short fact. Another short fact.", max_chars=18)
        self.assertEqual(" ".join(chunks), "A short fact. Another short fact.")

    def test_round_trip_whitespace(self):
        text = "  First fact.   Second fact, with detail.  "
        chunks = chunk_text(text, max_chars=20)
        self.assertEqual(
            "".join(text.split()),
            "".join(chunk_round_trip_text(chunks).split()),
        )

    def test_years_and_numbers_remain_in_chunk(self):
        text = "Singapore grew from 1965 to 2020. The 3.14 metre level matters."
        chunks = chunk_text(text, max_chars=35)
        joined = "".join("".join(chunks).split())
        self.assertIn("1965", joined)
        self.assertIn("2020", joined)
        self.assertIn("3.14", joined)

    def test_invalid_limit(self):
        with self.assertRaises(ValueError):
            chunk_text("Text", max_chars=0)

    def test_newline_normalization_does_not_loss_text(self):
        text = "One line.\nSecond line."
        chunks = chunk_text(text)
        self.assertEqual("".join(text.split()), "".join(chunk_round_trip_text(chunks).split()))

    def test_question_and_exclamation(self):
        self.assertEqual(split_sentences("Why now? Because! Good."), ["Why now?", "Because!", "Good."])

    def test_semicolon_stays_in_sentence(self):
        text = "First clause; second clause. Next fact."
        self.assertEqual(split_sentences(text), ["First clause; second clause.", "Next fact."])

    def test_mr_abbreviation(self):
        self.assertEqual(split_sentences("Mr. Tan spoke. Then left."), ["Mr. Tan spoke.", "Then left."])

    def test_prof_abbreviation(self):
        self.assertEqual(split_sentences("Prof. Tan explained. The class listened."), ["Prof. Tan explained.", "The class listened."])

    def test_punctuation_after_quotes(self):
        sentences = split_sentences('He said "go". She agreed.')
        self.assertEqual(sentences, ['He said "go".', "She agreed."])

    def test_negative_not_split(self):
        self.assertEqual(split_sentences("The change was -1.5 metres. Then 10.0."), ["The change was -1.5 metres.", "Then 10.0."])

    def test_chunk_limit_is_never_exceeded_for_normal_words(self):
        text = " ".join(["word"] * 100) + "."
        chunks = chunk_text(text, max_chars=40)
        self.assertTrue(all(len(chunk) <= 40 for chunk in chunks))

    def test_sentence_boundary_preferred_over_word_boundary(self):
        chunks = chunk_text("This is first. This is much longer and second.", max_chars=30)
        self.assertGreaterEqual(len(chunks), 2)


class TestPronunciationLexicon(unittest.TestCase):
    def test_load_default_entries_are_unverified(self):
        lexicon = load_lexicon()
        self.assertGreaterEqual(len(lexicon), 3)
        self.assertTrue(all(meta["unverified"] is True for meta in lexicon.values()))

    def test_apply_replacement(self):
        text = "Singapore and Bangkok face change."
        applied = apply_pronunciation(text)
        self.assertIn("Sing-ah-pore", applied)
        self.assertIn("Bang-kock", applied)

    def test_case_insensitive(self):
        result = apply_pronunciation("Visit SINGAPORE.", {"singapore": {"respelling": "test", "unverified": True}})
        self.assertEqual(result, "Visit test.")

    def test_whole_word_only(self):
        lexicon = {"Quito": {"respelling": "Kee-to", "unverified": True}}
        self.assertEqual(apply_pronunciation("Quito", lexicon), "Kee-to")
        self.assertEqual(apply_pronunciation("Quitonian", lexicon), "Quitonian")

    def test_verified_metadata_not_accepted(self):
        lexicon = {"X": {"respelling": "Why", "unverified": False}}
        self.assertEqual(apply_pronunciation("X", lexicon), "X")

    def test_custom_json_lexicon(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "lexicon.json"
            path.write_text(json.dumps({"Delta": {"respelling": "Dell-ta", "unverified": True}}), encoding="utf-8")
            lexicon = load_lexicon(path)
            self.assertEqual(apply_pronunciation("Delta", lexicon), "Dell-ta")

    def test_missing_name_unchanged(self):
        lexicon = {"Quito": {"respelling": "Kee-to", "unverified": True}}
        self.assertEqual(apply_pronunciation("Manila", lexicon), "Manila")
