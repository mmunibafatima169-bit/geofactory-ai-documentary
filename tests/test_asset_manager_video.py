"""Tests for register_video_asset shared rights validation."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from geofactory.media.asset_manager import (
    ALLOWED_LICENSES,
    AssetRightsError,
    register_video_asset,
)
from geofactory.core.database import Database
from geofactory.pipeline.orchestrator import create_job


class TestRegisterVideoAssetRights(unittest.TestCase):
    def setUp(self) -> None:
        self.db_dir = Path(tempfile.mkdtemp())
        self.db = Database(self.db_dir / "test.db")
        self.db.initialize()
        job = create_job(self.db, "Test Topic", "Test Question", self.db_dir)
        self.job_id = job["id"]
        # Create a minimal valid MP4 using ffmpeg lavfi (synthetic)
        self.video_path = Path(tempfile.mkdtemp()) / "test.mp4"
        result = subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-f", "lavfi",
            "-i", "color=c=blue:s=320x180:r=30", "-t", "1",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(self.video_path)
        ], capture_output=True, text=True, timeout=30)
        if result.returncode != 0:
            self.skipTest(f"ffmpeg not available: {result.stderr}")

    def tearDown(self) -> None:
        if self.video_path.exists():
            self.video_path.unlink()
        if self.video_path.parent.exists():
            shutil.rmtree(self.video_path.parent, ignore_errors=True)
        if self.db_dir.exists():
            shutil.rmtree(self.db_dir, ignore_errors=True)

    def test_pexels_licence_accepted(self) -> None:
        """Pexels License should be accepted (in ALLOWED_MEDIA_LICENSES for video)."""
        asset_id = register_video_asset(
            self.db, self.job_id, self.video_path,
            "https://www.pexels.com/video/12345", "Pexels Creator",
            "Pexels License", "Pexels Creator, Pexels License", True,
        )
        self.assertTrue(asset_id.startswith("ast-"))

    def test_pixabay_licence_accepted(self) -> None:
        """Pixabay Content License should be accepted (in ALLOWED_MEDIA_LICENSES for video)."""
        asset_id = register_video_asset(
            self.db, self.job_id, self.video_path,
            "https://www.pixabay.com/video/12345", "Pixabay Creator",
            "Pixabay Content License", "Pixabay Creator, Pixabay Content License", True,
        )
        self.assertTrue(asset_id.startswith("ast-"))

    def test_unknown_licence_rejected(self) -> None:
        """Unknown licence should be rejected for video."""
        with self.assertRaises(AssetRightsError) as cm:
            register_video_asset(
                self.db, self.job_id, self.video_path,
                "https://example.com/video", "Creator",
                "Unknown Licence", "Creator, Unknown Licence", True,
            )
        self.assertIn("not in the accepted reuse list", str(cm.exception))

    def test_allowed_licence_accepted(self) -> None:
        """CC-BY-4.0 should be accepted."""
        asset_id = register_video_asset(
            self.db, self.job_id, self.video_path,
            "https://example.invalid/video", "Test Creator",
            "CC-BY-4.0", "Test attribution", True,
        )
        self.assertTrue(asset_id.startswith("ast-"))

    def test_cc0_accepted(self) -> None:
        """CC0-1.0 should be accepted."""
        asset_id = register_video_asset(
            self.db, self.job_id, self.video_path,
            "https://example.invalid/video", "Test Creator",
            "CC0-1.0", "Test attribution", True,
        )
        self.assertTrue(asset_id.startswith("ast-"))

    def test_missing_file_rejected(self) -> None:
        """Non-existent file should raise FileNotFoundError (from Path.resolve)."""
        missing_path = Path("/nonexistent/video.mp4")
        with self.assertRaises(FileNotFoundError):
            register_video_asset(
                self.db, self.job_id, missing_path,
                "https://example.invalid/video", "Test Creator",
                "CC-BY-4.0", "Test attribution", True,
            )

    def test_empty_file_rejected(self) -> None:
        """Empty file should be rejected."""
        empty_path = Path(tempfile.mkdtemp()) / "empty.mp4"
        empty_path.write_bytes(b"")
        try:
            with self.assertRaises(AssetRightsError) as cm:
                register_video_asset(
                    self.db, self.job_id, empty_path,
                    "https://example.invalid/video", "Test Creator",
                    "CC-BY-4.0", "Test attribution", True,
                )
            self.assertIn("empty", str(cm.exception).lower())
        finally:
            shutil.rmtree(empty_path.parent, ignore_errors=True)

    def test_missing_source_url_rejected(self) -> None:
        """Invalid origin URL should be rejected."""
        with self.assertRaises(AssetRightsError) as cm:
            register_video_asset(
                self.db, self.job_id, self.video_path,
                "http://not-https.invalid/video", "Test Creator",
                "CC-BY-4.0", "Test attribution", True,
            )
        self.assertIn("HTTPS URL", str(cm.exception))

    def test_missing_creator_rejected(self) -> None:
        """Empty creator should be rejected."""
        with self.assertRaises(AssetRightsError) as cm:
            register_video_asset(
                self.db, self.job_id, self.video_path,
                "https://example.invalid/video", "",  # empty creator
                "CC-BY-4.0", "Test attribution", True,
            )
        self.assertIn("Creator and attribution text are required", str(cm.exception))

    def test_missing_attribution_rejected(self) -> None:
        """Empty attribution should be rejected."""
        with self.assertRaises(AssetRightsError) as cm:
            register_video_asset(
                self.db, self.job_id, self.video_path,
                "https://example.invalid/video", "Test Creator",
                "CC-BY-4.0", "",  # empty attribution
                True,
            )
        self.assertIn("Creator and attribution text are required", str(cm.exception))

    def test_non_commercial_rejected(self) -> None:
        """Non-commercial use should be rejected."""
        with self.assertRaises(AssetRightsError) as cm:
            register_video_asset(
                self.db, self.job_id, self.video_path,
                "https://example.invalid/video", "Test Creator",
                "CC-BY-4.0", "Test attribution", False,  # commercial_use=False
            )
        self.assertIn("commercial use", str(cm.exception).lower())

    def test_sha256_stored(self) -> None:
        """SHA-256 should be computed and stored."""
        asset_id = register_video_asset(
            self.db, self.job_id, self.video_path,
            "https://example.invalid/video", "Test Creator",
            "CC-BY-4.0", "Test attribution", True,
        )
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT file_sha256 FROM assets WHERE id = ?", (asset_id,)
            ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(len(row["file_sha256"]), 64)  # SHA-256 hex

    def test_symlink_rejected(self) -> None:
        """Symlinks should be rejected."""
        link_dir = Path(tempfile.mkdtemp())
        link_path = link_dir / "link.mp4"
        link_path.symlink_to(self.video_path)
        try:
            with self.assertRaises(AssetRightsError) as cm:
                register_video_asset(
                    self.db, self.job_id, link_path,
                    "https://example.invalid/video", "Test Creator",
                    "CC-BY-4.0", "Test attribution", True,
                )
            self.assertIn("symbolic link", str(cm.exception))
        finally:
            shutil.rmtree(link_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
