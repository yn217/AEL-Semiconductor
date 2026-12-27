"""Run the CommandRegistry (docs/78 6.1) node checks."""
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class CommandRegistry(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node is required")
    def test_command_registry_contract(self):
        done = subprocess.run(["node", str(ROOT / "tests/command_registry.mjs")],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("command registry ok", done.stdout)


if __name__ == "__main__":
    unittest.main()
