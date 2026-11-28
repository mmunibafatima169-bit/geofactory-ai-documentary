"""Test to reproduce the render lookup failure for map scenes.

This test uses synthetic fixtures without network/ffmpeg/PIL.
It tests the production validation logic directly.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

from geofactory.cli import validate_smoke_allocations
from geofactory.media.documentary_renderer import load_asset_records, validate_asset_record, ALLOWED_MEDIA_LICENSES, DocumentaryRenderError
from geofactory.core.config import FactoryConfig
from geofactory.core.database import Database
from geofactory.pipeline.orchestrator import create_job
from geofactory.media.asset_manager import register_asset, register_video_asset, AssetRightsError


class TestRenderLookupFailure(unittest.TestCase):
    """Tests for the render lookup failure fix using validate_smoke_allocations."""

    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp())
        self.package_dir = self.tmp_dir / "package"
        self.package_dir.mkdir(parents=True)
        
        # Create a minimal FactoryConfig for validation
        self.config = FactoryConfig(
            root=self.tmp_dir,
            database_path=str(self.tmp_dir / "test.db"),
            output_dir=str(self.tmp_dir / "output"),
            ffmpeg="ffmpeg",
            ffprobe="ffprobe",
            width=1920,
            height=1080,
        )

    def tearDown(self) -> None:
        import shutil
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_validate_smoke_allocations_fails_when_map_scene_not_registered(self):
        """
        validate_smoke_allocations should raise ValueError when map scene is in allocations
        but not registered in the DB (no asset record found by path).
        """
        # Create scene manifest with a map_context scene
        manifest = {
            "scenes": [
                {"scene_id": "sc-001", "visual_objective": "map_context"},
            ]
        }
        (self.package_dir / "scene_manifest.json").write_text(json.dumps(manifest))
        
        # Create allocations with a map scene candidate pointing to a file that doesn't exist in DB
        allocations = {
            "job_id": "test-job",
            "allocations": {
                "sc-001": [{
                    "asset_id": "smoke-map-USA",
                    "title": "Smoke USA map",
                    "description": "Natural Earth USA map scene",
                    "media_type": "video",
                    "source_page": "https://www.naturalearthdata.com/",
                    "download_url": "https://www.naturalearthdata.com/",
                    "creator": "Natural Earth",
                    "licence": "Public Domain",
                    "licence_url": "https://creativecommons.org/publicdomain/mark/1.0/",
                    "accessed_at": "",
                    "local_path": "/nonexistent/map_usa.mp4",
                }]
            }
        }
        (self.package_dir / "asset_allocations.json").write_text(json.dumps(allocations))
        
        # No DB records - the map scene is not registered
        db_records = []
        
        # Should raise ValueError with the expected message
        with self.assertRaises(ValueError) as cm:
            validate_smoke_allocations(self.package_dir, db_records, self.config)
        
        self.assertIn("No valid asset or map scene for scenes: sc-001", str(cm.exception))

    def test_validate_smoke_allocations_passes_when_map_scene_registered(self):
        """
        validate_smoke_allocations should pass when map scene is properly registered in DB.
        """
        # Create a dummy map video file
        map_video_path = self.package_dir / "maps" / "USA-01.mp4"
        map_video_path.parent.mkdir(parents=True)
        # Write minimal MP4 header
        map_video_content = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
        map_video_path.write_bytes(map_video_content)
        map_hash = "3bee83cd93579b8504f6102a3ea57af43d230bdfefd60acc239c198aebb2136d"
        
        # Create scene manifest with a map_context scene
        manifest = {
            "scenes": [
                {"scene_id": "sc-001", "visual_objective": "map_context"},
            ]
        }
        (self.package_dir / "scene_manifest.json").write_text(json.dumps(manifest))
        
        # Create allocations with map scene candidate
        allocations = {
            "job_id": "test-job",
            "allocations": {
                "sc-001": [{
                    "asset_id": "smoke-map-USA",
                    "title": "Smoke USA map",
                    "description": "Natural Earth USA map scene",
                    "media_type": "video",
                    "source_page": "https://www.naturalearthdata.com/",
                    "download_url": "https://www.naturalearthdata.com/",
                    "creator": "Natural Earth",
                    "licence": "Public Domain",
                    "licence_url": "https://creativecommons.org/publicdomain/mark/1.0/",
                    "accessed_at": "",
                    "local_path": str(map_video_path.resolve()),
                }]
            }
        }
        (self.package_dir / "asset_allocations.json").write_text(json.dumps(allocations))
        
        # Create DB record for the map scene (simulating register_video_asset)
        # Use the exact resolved path that will be looked up
        resolved_map_path = str(map_video_path.resolve())
        db_records = [{
            "id": "ast-map123",
            "job_id": "test-job",
            "title": "Smoke USA map",
            "publisher": "Natural Earth",
            "path": resolved_map_path,
            "origin_url": "https://www.naturalearthdata.com/",
            "creator": "Natural Earth",
            "licence": "Public Domain",
            "licence_url": "https://creativecommons.org/publicdomain/mark/1.0/",
            "attribution": "Natural Earth, Public Domain, https://www.naturalearthdata.com/",
            "commercial_use": 1,
            "file_sha256": map_hash,
            "retrieved_at": "2024-01-01T00:00:00",
            "media_type": "video",
        }]
        
        # Should not raise - validation passes
        result = validate_smoke_allocations(self.package_dir, db_records, self.config)
        self.assertIn("allocations", result)
        self.assertEqual(len(result["allocations"]["sc-001"]), 1)

    def test_validate_smoke_allocations_fails_when_commons_asset_not_registered(self):
        """
        validate_smoke_allocations should raise ValueError when Commons asset is in allocations
        but not registered in the DB.
        """
        # Create a dummy image file
        image_path = self.package_dir / "assets" / "test.jpg"
        image_path.parent.mkdir(parents=True)
        # Write minimal JPEG header
        image_path.write_bytes(b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")
        
        # Create scene manifest with a photo_evidence scene
        manifest = {
            "scenes": [
                {"scene_id": "sc-001", "visual_objective": "photo_evidence"},
            ]
        }
        (self.package_dir / "scene_manifest.json").write_text(json.dumps(manifest))
        
        # Create allocations with Commons asset candidate
        allocations = {
            "job_id": "test-job",
            "allocations": {
                "sc-001": [{
                    "asset_id": "smoke-commons-1",
                    "title": "Smoke Commons image",
                    "description": "Downloaded Commons asset",
                    "media_type": "image",
                    "source_page": "https://commons.wikimedia.org/wiki/File:Test.jpg",
                    "download_url": "https://commons.wikimedia.org/wiki/File:Test.jpg",
                    "creator": "Real Creator Name",
                    "licence": "CC-BY-4.0",
                    "licence_url": "https://creativecommons.org/licenses/by/4.0/",
                    "accessed_at": "",
                    "local_path": str(image_path.resolve()),
                }]
            }
        }
        (self.package_dir / "asset_allocations.json").write_text(json.dumps(allocations))
        
        # No DB records - the Commons asset is not registered
        db_records = []
        
        # Should raise ValueError
        with self.assertRaises(ValueError) as cm:
            validate_smoke_allocations(self.package_dir, db_records, self.config)
        
        self.assertIn("No valid asset or map scene for scenes: sc-001", str(cm.exception))

    def test_validate_smoke_allocations_passes_when_commons_asset_registered(self):
        """
        validate_smoke_allocations should pass when Commons asset is properly registered in DB.
        """
        # Create a dummy image file
        image_path = self.package_dir / "assets" / "test.jpg"
        image_path.parent.mkdir(parents=True)
        image_content = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        image_path.write_bytes(image_content)
        image_hash = "a30f31a6a61325012e8c25deb3bd9b59dc9a2b4350b2b18e3c02dca9a87fea0b"
        
        # Create scene manifest with a photo_evidence scene
        manifest = {
            "scenes": [
                {"scene_id": "sc-001", "visual_objective": "photo_evidence"},
            ]
        }
        (self.package_dir / "scene_manifest.json").write_text(json.dumps(manifest))
        
        # Create allocations with Commons asset candidate
        allocations = {
            "job_id": "test-job",
            "allocations": {
                "sc-001": [{
                    "asset_id": "smoke-commons-1",
                    "title": "Smoke Commons image",
                    "description": "Downloaded Commons asset",
                    "media_type": "image",
                    "source_page": "https://commons.wikimedia.org/wiki/File:Test.jpg",
                    "download_url": "https://commons.wikimedia.org/wiki/File:Test.jpg",
                    "creator": "Real Creator Name",
                    "licence": "CC-BY-4.0",
                    "licence_url": "https://creativecommons.org/licenses/by/4.0/",
                    "accessed_at": "",
                    "local_path": str(image_path.resolve()),
                }]
            }
        }
        (self.package_dir / "asset_allocations.json").write_text(json.dumps(allocations))
        
        # Create DB record for the Commons asset (simulating register_asset)
        # Use the exact resolved path that will be looked up
        resolved_image_path = str(image_path.resolve())
        db_records = [{
            "id": "ast-commons123",
            "job_id": "test-job",
            "title": "Smoke Commons image",
            "publisher": "Wikimedia Commons",
            "path": resolved_image_path,
            "origin_url": "https://commons.wikimedia.org/wiki/File:Test.jpg",
            "creator": "Real Creator Name",
            "licence": "CC-BY-4.0",
            "licence_url": "https://creativecommons.org/licenses/by/4.0/",
            "attribution": "Real Creator Name, CC-BY-4.0, https://commons.wikimedia.org/wiki/File:Test.jpg",
            "commercial_use": 1,
            "file_sha256": image_hash,
            "retrieved_at": "2024-01-01T00:00:00",
            "media_type": "image",
        }]
        
        # Should not raise - validation passes
        result = validate_smoke_allocations(self.package_dir, db_records, self.config)
        self.assertIn("allocations", result)
        self.assertEqual(len(result["allocations"]["sc-001"]), 1)

    def test_validate_smoke_allocations_checks_licence_and_commercial_use(self):
        """
        validate_smoke_allocations should fail if asset has disallowed licence or non-commercial.
        """
        image_path = self.package_dir / "assets" / "test.jpg"
        image_path.parent.mkdir(parents=True)
        image_content = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        image_path.write_bytes(image_content)
        image_hash = "a30f31a6a61325012e8c25deb3bd9b59dc9a2b4350b2b18e3c02dca9a87fea0b"
        
        manifest = {"scenes": [{"scene_id": "sc-001", "visual_objective": "photo_evidence"}]}
        (self.package_dir / "scene_manifest.json").write_text(json.dumps(manifest))
        
        allocations = {
            "job_id": "test-job",
            "allocations": {
                "sc-001": [{
                    "asset_id": "smoke-commons-1",
                    "title": "Smoke Commons image",
                    "media_type": "image",
                    "creator": "Real Creator",
                    "licence": "CC-BY-4.0",
                    "licence_url": "https://creativecommons.org/licenses/by/4.0/",
                    "accessed_at": "",
                    "local_path": str(image_path.resolve()),
                }]
            }
        }
        (self.package_dir / "asset_allocations.json").write_text(json.dumps(allocations))
        
        # DB record with non-commercial use - should fail
        resolved_image_path = str(image_path.resolve())
        db_records = [{
            "id": "ast-commons123",
            "job_id": "test-job",
            "title": "Smoke Commons image",
            "publisher": "Wikimedia Commons",
            "path": resolved_image_path,
            "origin_url": "https://commons.wikimedia.org/wiki/File:Test.jpg",
            "creator": "Real Creator",
            "licence": "CC-BY-4.0",
            "licence_url": "https://creativecommons.org/licenses/by/4.0/",
            "attribution": "Real Creator, CC-BY-4.0",
            "commercial_use": 0,  # NON-COMMERCIAL
            "file_sha256": image_hash,
            "retrieved_at": "2024-01-01T00:00:00",
            "media_type": "image",
        }]
        
        with self.assertRaises(ValueError) as cm:
            validate_smoke_allocations(self.package_dir, db_records, self.config)
        
        # Should fail with validation error (code_error from validate_asset_record)
        self.assertIn("sc-001", str(cm.exception))

    def test_validate_smoke_allocations_collects_validation_errors(self):
        """
        validate_smoke_allocations should return validation_errors in result for debugging.
        """
        image_path = self.package_dir / "assets" / "test.jpg"
        image_path.parent.mkdir(parents=True)
        image_content = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        image_path.write_bytes(image_content)
        image_hash = "a30f31a6a61325012e8c25deb3bd9b59dc9a2b4350b2b18e3c02dca9a87fea0b"
        
        manifest = {"scenes": [{"scene_id": "sc-001", "visual_objective": "photo_evidence"}]}
        (self.package_dir / "scene_manifest.json").write_text(json.dumps(manifest))
        
        allocations = {
            "job_id": "test-job",
            "allocations": {
                "sc-001": [{
                    "asset_id": "smoke-commons-1",
                    "title": "Smoke Commons image",
                    "media_type": "image",
                    "creator": "Real Creator",
                    "licence": "CC-BY-4.0",
                    "licence_url": "https://creativecommons.org/licenses/by/4.0/",
                    "accessed_at": "",
                    "local_path": str(image_path.resolve()),
                }]
            }
        }
        (self.package_dir / "asset_allocations.json").write_text(json.dumps(allocations))
        
        # Create DB record for the Commons asset (simulating register_asset)
        # Use the exact resolved path that will be looked up
        resolved_image_path = str(image_path.resolve())
        db_records = [{
            "id": "ast-commons123",
            "job_id": "test-job",
            "title": "Smoke Commons image",
            "publisher": "Wikimedia Commons",
            "path": resolved_image_path,
            "origin_url": "https://commons.wikimedia.org/wiki/File:Test.jpg",
            "creator": "Real Creator",
            "licence": "CC-BY-4.0",
            "licence_url": "https://creativecommons.org/licenses/by/4.0/",
            "attribution": "Real Creator, CC-BY-4.0",
            "commercial_use": 1,
            "file_sha256": image_hash,
            "retrieved_at": "2024-01-01T00:00:00",
            "media_type": "image",
        }]
        
        result = validate_smoke_allocations(self.package_dir, db_records, self.config)
        self.assertIn("validation_errors", result)
        # Should have empty validation_errors for valid case
        self.assertEqual(len(result["validation_errors"]), 0)


if __name__ == "__main__":
    unittest.main()
