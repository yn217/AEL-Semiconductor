"""#384 — isolated candidate acceptance, with independently stated expectations."""
import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests" / "unit"), str(ROOT)]
from test_chiplet_scoped_analysis import fixture, analyze


class ChipletAcceptance(unittest.TestCase):
    def test_at01_normal_and_boundaries(self):
        records, ends, runtime = fixture()
        result = analyze(records, ends, runtime)["links"][0]
        self.assertEqual((result["status"], result["accept"]), ("pass", "denied"))
        self.assertEqual(result["standardConformance"], "not_assessed")
        self.assertEqual([p["status"] for p in result["physical"]], ["external", "external"])

    def test_at02_injected_faults(self):
        for field, value, expected in [
            ("width", 2, "WIDTH_MISMATCH"),
            ("format", "other", "FORMAT_MISMATCH"),
            ("creditUnit", "other", "CREDIT_UNIT_MISMATCH"),
            ("laneMap", [1], "LANE_MAP_MISMATCH"),
        ]:
            records, ends, runtime = fixture()
            ends[("LINK-1", "DIE-B")][field] = value
            result = analyze(records, ends, runtime)["links"][0]
            self.assertEqual(result["status"], "fail")
            self.assertIn(expected, [f["code"] for f in result["findings"]])

    def test_at03_undefined_recovery_and_training(self):
        records, ends, runtime = fixture()
        records[2]["acceptAllowed"] = dict(status="unknown", reason="not specified")
        del runtime["LINK-1"]["recovery"]["one_side_reset"]["inflight"]
        result = analyze(records, ends, runtime)["links"][0]
        self.assertEqual(result["status"], "unknown")
        self.assertTrue({"TRAINING_ACCEPT_UNDEFINED", "INFLIGHT_UNDEFINED"} <=
                        {f["code"] for f in result["findings"]})

    def test_at05_stale_evidence_never_passes(self):
        for key in ("snapshot", "profile"):
            records, ends, runtime = fixture()
            for value in list(ends.values()) + list(runtime.values()):
                value[key] = "old"
            result = analyze(records, ends, runtime)["links"][0]
            self.assertEqual((result["status"], result["accept"]), ("unknown", "unknown"))


if __name__ == "__main__":
    unittest.main()
