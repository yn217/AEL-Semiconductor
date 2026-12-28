"""The incremental RTL implementation stays available through its legacy name."""
import importlib
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]


class IncrementalPackageTest(unittest.TestCase):
    def test_legacy_import_is_the_packaged_module(self):
        code = (
            "import incremental_rtl as legacy; "
            "from sael.analysis import incremental_rtl as packaged; "
            "assert legacy is packaged; "
            "cache = legacy.UnitCache(1); cache.put('unit', {'ok': True}); "
            "assert packaged.UnitCache and cache.get('unit') == {'ok': True}"
        )
        result = subprocess.run([sys.executable, "-B", "-c", code], cwd=ROOT,
                                capture_output=True, text=True, encoding="utf8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_move_is_recorded_without_removing_legacy_distribution(self):
        ledger = json.loads((ROOT / "inventory/dir03-package-moves.json").read_text(encoding="utf8"))
        moves = [m for m in ledger["moves"] if m["old_path"] == "incremental_rtl.py"]
        self.assertEqual(len(moves), 1)
        self.assertEqual(moves[0]["new_path"], "src/sael/analysis/incremental_rtl.py")
        self.assertTrue((ROOT / moves[0]["new_path"]).is_file())
        self.assertIn('"incremental_rtl"', (ROOT / "pyproject.toml").read_text(encoding="utf8"))


if __name__ == "__main__":
    unittest.main()
