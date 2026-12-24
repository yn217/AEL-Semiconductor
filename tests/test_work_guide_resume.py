"""Run the Node check for the work guide's resume query and pane validation."""
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class WorkGuideResume(unittest.TestCase):
    def test_resume_validation(self):
        result = subprocess.run(["node", str(ROOT / "tests/work_guide_resume.mjs")],
                                capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS", result.stdout)


if __name__ == "__main__":
    unittest.main()
