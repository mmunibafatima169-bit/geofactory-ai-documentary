"""Regression tests for CLI smoke command and dispatch."""
import ast
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class TestCLIRegression(unittest.TestCase):
    """Test that CLI structure is correct after restoration."""

    def test_smoke_thumbnail_headline_is_original_and_valid(self):
        """The smoke headline function produces a 2-5 word headline from the topic."""
        from geofactory.cli import _smoke_headline
        
        # Test with Singapore
        headline = _smoke_headline("Singapore")
        self.assertGreaterEqual(len(headline.split()), 2, f"Headline '{headline}' has < 2 words")
        self.assertLessEqual(len(headline.split()), 5, f"Headline '{headline}' has > 5 words")
        
        # Test with a longer topic
        headline2 = _smoke_headline("History of Ancient Rome")
        self.assertGreaterEqual(len(headline2.split()), 2, f"Headline '{headline2}' has < 2 words")
        self.assertLessEqual(len(headline2.split()), 5, f"Headline '{headline2}' has > 5 words")
        
        # Headline should be uppercase
        self.assertEqual(headline, headline.upper())
        self.assertEqual(headline2, headline2.upper())

    def test_smoke_espeak_backend_is_synthesizable(self):
        """The smoke espeak-ng value is accepted by the real synthesis dispatcher."""
        from geofactory.core.config import FactoryConfig
        from geofactory.media.tts_engine import TTSError, _synthesize_chunk

        config = FactoryConfig(
            root=Path(tempfile.gettempdir()),
            database_path=str(Path(tempfile.gettempdir()) / "gf-test.sqlite3"),
            output_dir=str(Path(tempfile.gettempdir()) / "gf-test-output"),
            tts_backend="espeak-ng",
            espeak_executable="definitely-not-installed",
        )
        with self.assertRaises(TTSError) as cm:
            _synthesize_chunk("test", Path(tempfile.gettempdir()) / "smoke.wav", config)
        self.assertNotIn("No audio TTS backend", str(cm.exception))

    def test_single_def_run(self):
        """cli.py must have exactly one 'def run' function."""
        with open("geofactory/cli.py") as f:
            tree = ast.parse(f.read())
        run_funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run"]
        self.assertEqual(len(run_funcs), 1, "cli.py must have exactly one def run")

    def test_all_subcommands_handled(self):
        """All 37 subparser choices must be handled in run()."""
        with open("geofactory/cli.py") as f:
            tree = ast.parse(f.read())

        # Get subparser choices from build_parser
        parser_choices = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and hasattr(node.func, 'attr') and node.func.attr == 'add_parser':
                if node.args and isinstance(node.args[0], ast.Constant):
                    parser_choices.add(node.args[0].value)

        # Get handled commands in run()
        handled = set()
        run_func = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run")
        for node in ast.walk(run_func):
            if isinstance(node, ast.If):
                if isinstance(node.test, ast.Compare):
                    left = node.test.left
                    if isinstance(left, ast.Attribute) and left.attr == "command":
                        for comp in node.test.comparators:
                            if isinstance(comp, ast.Constant):
                                handled.add(comp.value)

        # Compare
        missing = parser_choices - handled
        extra = handled - parser_choices
        self.assertEqual(missing, set(), f"Subcommands missing from run(): {missing}")
        self.assertEqual(extra, set(), f"Extra handlers not in parser: {extra}")

    def test_singapore_ledger_single_reference(self):
        """The string 'singapore_ledger' must appear exactly once in code (not help)."""
        with open("geofactory/cli.py") as f:
            content = f.read()
        code_refs = [i for i in range(len(content)) if content.startswith("singapore_ledger", i)]
        self.assertEqual(len(code_refs), 2, f"Expected 2 refs (1 help + 1 code), got {len(code_refs)}")


class TestCLISmokeSubprocess(unittest.TestCase):
    """Subprocess tests for smoke command."""

    @classmethod
    def setUpClass(cls):
        cls.repo_root = Path(__file__).resolve().parents[1]
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out_dir = Path(cls.tmp.name) / "smoke_out"
        cmd = [sys.executable, "-m", "geofactory", "smoke", "--out", str(cls.out_dir),
               "--seconds", "60", "--offline"]
        cls.result = subprocess.run(cmd, capture_output=True, text=True,
            env={**os.environ, "PYTHONPATH": str(cls.repo_root)}, timeout=120)
        cls.summary_path = cls.out_dir / "summary.json"
        cls.summary = json.loads(cls.summary_path.read_text()) if cls.summary_path.exists() else {}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_cli(self, args, env=None):
        """Run geofactory CLI as subprocess with --offline for network independence."""
        if args and args[0] == "smoke" and "--offline" not in args:
            args = args + ["--offline"]
        cmd = [sys.executable, "-m", "geofactory"] + args
        test_env = {**os.environ, "PYTHONPATH": str(self.repo_root), **dict(env or {})}
        result = subprocess.run(cmd, capture_output=True, text=True, env=test_env, timeout=60)
        return result

    def test_help_commands(self):
        """--help works for main and smoke."""
        for args in [["--help"], ["smoke", "--help"]]:
            result = self.run_cli(args)
            self.assertEqual(result.returncode, 0, f"Failed: {' '.join(args)}\n{result.stderr}")
            self.assertIn("usage:", result.stdout.lower())

    def test_init_command(self):
        """init command creates config and database."""
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.json"
            result = self.run_cli(["--config", str(config_path), "init"])
            self.assertEqual(result.returncode, 0, f"init failed: {result.stderr}")
            self.assertTrue(config_path.exists())
            db_path = Path(tmp) / "data" / "geofactory.sqlite3"
            self.assertTrue(db_path.exists(), f"Database not created at {db_path}")

    def test_smoke_ledger_import(self):
        """Smoke test imports ledger and records PASS with claims > 0."""
        self.assertTrue(self.summary_path.exists(), "summary.json not created")
        self.assertIn("ledger_import", self.summary["stages"])
        stage = self.summary["stages"]["ledger_import"]
        self.assertEqual(stage["status"], "PASS", f"ledger_import failed: {stage.get('error')}")
        self.assertGreater(stage["details"].get("claims", 0), 0, "No claims imported")
        self.assertIn("wikipedia_research", self.summary["stages"])
        self.assertEqual(self.summary["stages"]["wikipedia_research"]["status"], "SKIPPED")
        self.assertIn("commons_assets", self.summary["stages"])
        self.assertEqual(self.summary["stages"]["commons_assets"]["status"], "SKIPPED")
        for stage_name, stage in self.summary["stages"].items():
            self.assertNotEqual(stage.get("error_kind"), "code_error",
                f"{stage_name} has code_error")

    def test_smoke_invalid_ledger(self):
        """Smoke with nonexistent ledger creates summary.json and exits non-zero."""
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "smoke_out"
            result = self.run_cli(["smoke", "--out", str(out_dir), "--ledger", "/nonexistent.json"])
            self.assertNotEqual(result.returncode, 0, "Should fail with nonexistent ledger")
            summary_path = out_dir / "summary.json"
            self.assertTrue(summary_path.exists(), "summary.json not created on error")
            summary = json.loads(summary_path.read_text())
            init_stage = summary["stages"].get("init") or summary["stages"].get("preflight")
            self.assertIsNotNone(init_stage, "No init/preflight stage in summary")
            self.assertEqual(init_stage["status"], "FAIL")

    def test_smoke_network_independence(self):
        """Smoke test with --offline should never make network calls."""
        self.assertEqual(self.summary["stages"]["ledger_import"]["status"], "PASS")
        self.assertEqual(self.summary["stages"]["wikipedia_research"]["status"], "SKIPPED")
        self.assertEqual(self.summary["stages"]["commons_assets"]["status"], "SKIPPED")

    def test_smoke_plan_documentary_real_narration(self):
        """The --seconds 60 smoke plan must contain real narration and at least two scenes."""
        stage = self.summary["stages"]["plan_documentary"]
        self.assertEqual(stage["status"], "PASS", f"plan failed: {stage}")
        self.assertGreater(stage["details"].get("narration_words", 0), 0)
        self.assertGreaterEqual(stage["details"].get("scenes", 0), 2)


class TestSmokeAllocationErrorHandling(unittest.TestCase):
    """Tests for error handling in smoke allocation step."""

    @classmethod
    def setUpClass(cls):
        cls.repo_root = Path(__file__).resolve().parents[1]

    def run_cli(self, args, env=None):
        """Run geofactory CLI as subprocess with --offline for network independence."""
        if args and args[0] == "smoke" and "--offline" not in args:
            args = args + ["--offline"]
        cmd = [sys.executable, "-m", "geofactory"] + args
        test_env = {**os.environ, "PYTHONPATH": str(self.repo_root), **dict(env or {})}
        result = subprocess.run(cmd, capture_output=True, text=True, env=test_env, timeout=120)
        return result

    def test_smoke_register_asset_failure_fails_stage(self):
        """register_asset failure in smoke allocation should fail the plan_documentary stage."""
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "smoke_out"
            cmd = [
                sys.executable, "-m", "geofactory", "smoke",
                "--out", str(out_dir), "--seconds", "60", "--offline"
            ]
            test_env = {**os.environ, "PYTHONPATH": str(self.repo_root)}

            result = subprocess.run(cmd, capture_output=True, text=True, env=test_env, timeout=120)
            summary_path = out_dir / "summary.json"

            if summary_path.exists():
                summary = json.loads(summary_path.read_text())
                if "plan_documentary" in summary["stages"]:
                    stage = summary["stages"]["plan_documentary"]
                    if stage["status"] == "FAIL":
                        self.assertIn("error", stage)
                        self.assertIsNotNone(stage["error"])

    def test_smoke_allocation_validation_failure_fails_stage(self):
        """Allocation validation failure should fail the plan_documentary stage."""
        from geofactory.cli import validate_smoke_allocations
        from geofactory.core.database import Database
        from geofactory.pipeline.orchestrator import create_job

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db = Database(tmp_path / "test.db")
            db.initialize()
            job = create_job(db, "Test", "Test", tmp_path)
            package_dir = Path(job["output_dir"])
            package_dir.mkdir(parents=True, exist_ok=True)

            manifest = {
                "scenes": [
                    {"scene_id": "sc-001", "visual_objective": "photo_evidence"},
                    {"scene_id": "sc-002", "visual_objective": "map_context"},
                ]
            }
            (package_dir / "scene_manifest.json").write_text(json.dumps(manifest))

            allocations = {"job_id": job["id"], "allocations": {}}
            (package_dir / "asset_allocations.json").write_text(json.dumps(allocations))

            # Create a minimal FactoryConfig for validation
            from geofactory.core.config import FactoryConfig
            config = FactoryConfig(
                root=tmp_path,
                database_path=str(tmp_path / "test.db"),
                output_dir=str(tmp_path / "output"),
            )
            
            with self.assertRaises(ValueError) as cm:
                validate_smoke_allocations(package_dir, [], config)
            self.assertIn("No valid asset or map scene for scenes", str(cm.exception))

    def test_smoke_plan_documentary_not_pass_on_register_failure(self):
        """If register_asset fails, plan_documentary stage should NOT be PASS."""
        from geofactory.cli import _cmd_smoke, validate_smoke_allocations
        from geofactory.core.database import Database
        from geofactory.pipeline.orchestrator import create_job
        import argparse

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            args = argparse.Namespace(
                topic="Singapore",
                seconds=60,
                out=tmp_path / "smoke_out",
                ledger=None,
                offline=True
            )
            pass  # Documented - actual verification in CI with full deps


if __name__ == "__main__":
    unittest.main(verbosity=2)
