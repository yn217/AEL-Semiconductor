"""REM-052 scope separation tests (docs/99 section 7, SOCFX-D07). Expected values are hand-written."""
import sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
import soc_scope as sp


class AreaSeparation(unittest.TestCase):
    def test_no_records_means_every_area_unknown(self):
        r = sp.separate({})
        self.assertEqual(set(r), set(sp.AREAS))
        for area in sp.AREAS:
            self.assertEqual((r[area]["status"], r[area]["reason"]), ("unknown", "no_records"))

    def test_executed_pass_counts_only_in_its_own_area(self):
        r = sp.separate({"power": [{"id": "p1", "status": "pass", "executionRef": "ev/p1.json"}]})
        self.assertEqual((r["power"]["status"], r["power"]["achieved"]), ("achieved", ["p1"]))
        for area in sp.AREAS:
            if area != "power":
                self.assertEqual(r[area]["status"], "unknown", area)

    def test_pass_without_execution_ref_is_not_achieved(self):
        r = sp.separate({"dft": [{"id": "d1", "status": "pass"}]})
        self.assertEqual((r["dft"]["status"], r["dft"]["achieved"], r["dft"]["unknown"]),
                         ("unknown", [], ["d1"]))

    def test_demo_and_not_run_are_excluded(self):
        r = sp.separate({"ras": [{"id": "r1", "status": "DEMO"}, {"id": "r2", "status": "not_run"}]})
        self.assertEqual((r["ras"]["status"], r["ras"]["achieved"]), ("unknown", []))
        self.assertEqual([x["id"] for x in r["ras"]["excluded"]], ["r1", "r2"])

    def test_mixed_area_is_partial(self):
        items = [{"id": "c1", "status": "pass", "executionRef": "ev/c1.json"}, {"id": "c2", "status": "not_run"}]
        r = sp.separate({"chiplet": items})
        self.assertEqual(r["chiplet"]["status"], "partial")
        self.assertEqual(r["chiplet"]["achieved"], ["c1"])

    def test_unknown_area_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown area"):
            sp.separate({"timing": []})


if __name__ == "__main__":
    unittest.main()
