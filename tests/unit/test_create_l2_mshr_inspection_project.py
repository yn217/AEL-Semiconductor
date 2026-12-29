"""Exercise the isolated L2 inspection project entry point."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
from tools.create_l2_mshr_inspection_project import create_project


class CreateL2MshrInspectionProjectTest(unittest.TestCase):
    def test_cli_registers_current_inspection_in_copy_only(self):
        source = ROOT / "examples/l2_mshr"
        with TemporaryDirectory() as folder:
            destination = Path(folder) / "inspection"
            result = subprocess.run([sys.executable, "-B", str(ROOT / "tools/create_l2_mshr_inspection_project.py"),
                                     "--destination", str(destination)], capture_output=True, text=True,
                                    encoding="utf8", timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout[:1500] + result.stderr)
            self.assertEqual(Path(json.loads(result.stdout)["project"]), destination.resolve())
            model = model_loader.load(destination)
            self.assertEqual(model.runs["EV-MSHR-STRUCTURAL-01"], "current")
            self.assertNotEqual(model.execution.get("REQ-MSHR-003"), "pass")
            self.assertTrue((destination / "verif/structural-inspection.log").is_file())
            self.assertFalse((source / "verif/structural-inspection.log").exists())
            with self.assertRaisesRegex(ValueError, "already exists"):
                create_project(source, destination)
            with self.assertRaisesRegex(ValueError, "outside"):
                create_project(source, source / "inspection-copy")
