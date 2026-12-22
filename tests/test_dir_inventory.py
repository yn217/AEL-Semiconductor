"""DIR-01: the migration ledger must cover every file of the pinned base tree exactly once."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import dir_inventory as di


class DirInventoryTest(unittest.TestCase):
    def test_ledger_matches_base_tree_without_collision(self):
        self.assertEqual(di.check(), [])

    def test_summary_is_consistent(self):
        led = json.loads(Path(di.LEDGER).read_text(encoding="utf-8"))
        self.assertEqual(led["summary"]["files"], len(led["entries"]))
        holds = [e for e in led["entries"] if e["category"] == "unclassified-hold"]
        self.assertEqual(led["summary"]["hold"], len(holds))
        self.assertTrue(all(e["hold_reason"] for e in holds))

    def test_detects_collision_and_missing(self):
        import tempfile

        led = json.loads(Path(di.LEDGER).read_text(encoding="utf-8"))
        led["entries"][1]["new_path"] = led["entries"][0]["new_path"]
        del led["entries"][5]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "l.json"
            p.write_text(json.dumps(led), encoding="utf-8")
            errs = di.check(str(p))
        self.assertTrue(any("collision" in e for e in errs))
        self.assertTrue(any("mismatch" in e for e in errs))


if __name__ == "__main__":
    unittest.main()
