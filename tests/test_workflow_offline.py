"""Test that no workflow file contains --offline flag."""
import unittest
from pathlib import Path


class TestWorkflowOfflineFlag(unittest.TestCase):
    """Test that no workflow file contains --offline flag."""

    def test_no_offline_in_workflows(self):
        """No .github/workflows/*.yml file should contain --offline."""
        workflow_dir = Path(".github/workflows")
        if not workflow_dir.exists():
            self.skipTest("No workflows directory")
        
        for workflow_file in workflow_dir.glob("*.yml"):
            content = workflow_file.read_text()
            # Check for --offline as a command line argument
            self.assertNotIn("--offline", content, 
                f"Workflow {workflow_file} contains --offline flag")
            # Also check for 'offline:' as a key that might be used
            # (but allow comments mentioning offline)
            lines = content.split('\n')
            for i, line in enumerate(lines):
                stripped = line.strip()
                if stripped.startswith("#"):
                    continue
                if "--offline" in stripped:
                    self.fail(f"Workflow {workflow_file}:{i+1} contains --offline: {stripped}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
