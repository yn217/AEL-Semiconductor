import sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
import soc_fixture_inventory as s


class T(unittest.TestCase):
    def test_oracles_pass(self):
        r = s.run()
        self.assertEqual(len(r), 10)
        self.assertTrue(all(x["status"] == "pass" for x in r), r)

    def test_digest_mismatch_conflicts(self):
        got = s.evaluate("EDA-D05", {"existingDigest": "A", "incomingDigest": "B"})
        self.assertEqual(got["httpStatus"], 409)

    def test_inventory_reports_soc_without_execution(self):
        inv = s.inventory()
        self.assertEqual(inv["soc"]["status"], "present")
        self.assertEqual(inv["executionStatus"], "not_run")
        self.assertTrue(all(i["independentAcceptance"] == "not_run" for i in inv["ips"]))

    def test_missing_ip_reported(self):
        with tempfile.TemporaryDirectory() as d:
            inv = s.inventory(d)
            self.assertTrue(all(i["missing"] == list(s.ARTIFACTS) for i in inv["ips"]))

    def test_synthetic_and_stale_excluded(self):
        self.assertEqual(s.valid_evidence_count([{"result": "pass"}, {"result": "pass", "synthetic": True},
                                                 {"result": "pass", "freshness": "stale"}]), 1)


if __name__ == "__main__":
    unittest.main()
