import importlib.util
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[2] / "tools" / "solver91_acceptance_preview.py"
spec = importlib.util.spec_from_file_location("solver91_acceptance_preview", path)
preview = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preview)


class Solver91FixedPreviewTest(unittest.TestCase):
    def test_fixed_partition_and_reachability_oracles(self):
        results = preview.run_vectors()
        self.assertEqual(len(results), 6)
        self.assertTrue(all(r["matches"] for r in results), results)
        self.assertEqual({r["id"] for r in results}, {"SOL-D02", "SOL-D03", "SOL-D05", "SOL-D06"})


if __name__ == "__main__":
    unittest.main()
