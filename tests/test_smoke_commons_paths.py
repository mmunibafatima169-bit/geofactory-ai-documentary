import tempfile
import unittest
from pathlib import Path

from geofactory.cli import commons_asset_paths


class TestCommonsAssetPaths(unittest.TestCase):
    def test_paths_resolved(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "asset.jpg"
            self.assertEqual(
                commons_asset_paths([{"path": str(path), "title": "a"}]),
                [path.resolve()],
            )

    def test_missing_path_raises(self):
        with self.assertRaisesRegex(ValueError, "no path"):
            commons_asset_paths([{"title": "x"}])

    def test_empty_raises(self):
        with self.assertRaises(ValueError):
            commons_asset_paths([])

    def test_none_path_raises(self):
        with self.assertRaisesRegex(ValueError, "no path"):
            commons_asset_paths([{"path": None, "title": "x"}])

    def test_source_has_no_fake_reregistration(self):
        source = Path("geofactory/cli.py").read_text(encoding="utf-8")
        self.assertNotIn("Smoke Commons asset", source)
        self.assertIn("commons_asset_paths(commons_assets_data)", source)
