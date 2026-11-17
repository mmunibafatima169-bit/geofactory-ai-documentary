"""Deterministic tests for the offline credits package."""

from __future__ import annotations

import unittest

from geofactory.credits import CreditsError, generate_credits, validate_assets
from geofactory.media.asset_manager import ALLOWED_LICENSES


def asset(
    title: str,
    licence: str = "CC-BY-4.0",
    *,
    author: str = "Jane Cartographer",
    source: str = "https://example.org/asset",
    licence_url: str = "https://creativecommons.org/licenses/by/4.0/",
) -> dict[str, str]:
    return {
        "id": title.lower().replace(" ", "-"),
        "title": title,
        "creator": author,
        "origin_url": source,
        "licence": licence,
        "licence_url": licence_url,
    }


class CreditsTests(unittest.TestCase):
    def test_cc_by_4_generates(self) -> None:
        text = generate_credits([asset("Map")])
        self.assertIn("## Map", text)
        self.assertIn("Author: Jane Cartographer", text)
        self.assertIn("Licence: CC-BY-4.0", text)

    def test_cc_by_sa_generates(self) -> None:
        text = generate_credits([asset("Photo", "CC-BY-SA-3.0")])
        self.assertIn("Licence: CC-BY-SA-3.0", text)

    def test_cc0_generates(self) -> None:
        text = generate_credits([asset("Public photo", "CC0-1.0", author="", source="", licence_url="")])
        self.assertIn("## Public photo", text)

    def test_public_domain_generates(self) -> None:
        text = generate_credits([asset("Natural Earth", "Public Domain", author="", source="")])
        self.assertIn("Licence: Public Domain", text)

    def test_missing_cc_by_author_rejected(self) -> None:
        with self.assertRaises(CreditsError):
            generate_credits([asset("Map", author="")])

    def test_missing_cc_by_source_rejected(self) -> None:
        with self.assertRaises(CreditsError):
            generate_credits([asset("Map", source="")])

    def test_missing_cc_by_sa_author_rejected(self) -> None:
        with self.assertRaises(CreditsError):
            generate_credits([asset("Photo", "CC-BY-SA-4.0", author="")])

    def test_reject_nc_licence(self) -> None:
        with self.assertRaises(CreditsError):
            generate_credits([asset("Stock", "CC-BY-NC-4.0")])

    def test_reject_nd_licence(self) -> None:
        with self.assertRaises(CreditsError):
            generate_credits([asset("Stock", "CC-BY-ND-4.0")])

    def test_reject_unknown_licence(self) -> None:
        with self.assertRaises(CreditsError):
            generate_credits([asset("Stock", "Unknown")])

    def test_validate_reports_each_error(self) -> None:
        errors = validate_assets([
            asset("Bad NC", "CC-BY-NC-4.0"),
            asset("Missing author", author="", source=""),
        ])
        self.assertTrue(any("not allowed" in e for e in errors))
        self.assertTrue(any("missing author" in e for e in errors))
        self.assertTrue(any("source URL" in e for e in errors))

    def test_duplicate_asset_id_once(self) -> None:
        duplicate = asset("Map")
        text = generate_credits([duplicate, dict(duplicate)])
        self.assertEqual(text.count("## Map"), 1)

    def test_duplicate_origin_once_when_no_id(self) -> None:
        first = asset("Map")
        first.pop("id")
        second = dict(first)
        text = generate_credits([first, second])
        self.assertEqual(text.count("## Map"), 1)

    def test_sorted_output(self) -> None:
        text = generate_credits([asset("Zulu"), asset("Alpha")])
        self.assertLess(text.index("## Alpha"), text.index("## Zulu"))

    def test_empty_assets(self) -> None:
        text = generate_credits([])
        self.assertIn("No external assets", text)

    def test_existing_gate_constants_match_subset(self) -> None:
        from geofactory.credits.generator import ALLOWED_CREDITS_LICENSES
        self.assertTrue(ALLOWED_CREDITS_LICENSES.issubset(ALLOWED_LICENSES))

    def test_all_allowed_gate_types_validate(self) -> None:
        for licence in sorted(ALLOWED_LICENSES):
            with self.subTest(licence=licence):
                item = asset("Allowed", licence, author="Jane", source="https://example.org")
                self.assertEqual(validate_assets([item]), [])

    def test_source_must_be_url(self) -> None:
        with self.assertRaises(CreditsError):
            generate_credits([asset("Map", source="not a url")])

    def test_deterministic_output(self) -> None:
        records = [asset("Zulu"), asset("Alpha")]
        self.assertEqual(generate_credits(records), generate_credits(records))

    def test_does_not_mutate_records(self) -> None:
        records = [asset("Map")]
        before = [dict(record) for record in records]
        generate_credits(records)
        self.assertEqual(records, before)

    def test_cc_by_all_versions_author_required(self) -> None:
        for licence in ("CC-BY-2.0", "CC-BY-3.0", "CC-BY-4.0"):
            with self.subTest(licence=licence):
                with self.assertRaises(CreditsError):
                    generate_credits([asset("Map", licence, author="")])


if __name__ == "__main__":
    unittest.main()
