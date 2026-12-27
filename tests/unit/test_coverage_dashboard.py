from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from coverage_report import dashboard
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_coverage_report import fixture


def model():
    m = fixture()
    m.snapshot_id = "a" * 64
    return m


class CoverageDashboardTest(unittest.TestCase):
    def test_unknown_denominator_has_no_rate_and_reason(self):
        data = dashboard(model())
        row = data["rows"][0]
        self.assertEqual(row["obligations"]["count"], 3)
        self.assertEqual(row["undecided"]["count"], 1)
        self.assertEqual(row["excluded"]["count"], 1)
        for key in ("plan", "implementation", "evaluated", "passed"):
            cell = row[key]
            self.assertEqual((cell["state"], cell["percent"], cell["numerator"], cell["denominator"]),
                             ("unknown", None, None, None))
            self.assertTrue(cell["reason"])

    def test_resolved_applicability_shows_numerator_and_denominator_independently(self):
        m = model()
        del m.records["REQ"]["acceptance"][2]
        m.by_kind["Requirement"][0]["acceptance"] = m.records["REQ"]["acceptance"]
        data = dashboard(m)
        row = data["rows"][0]
        self.assertEqual((row["plan"]["numerator"], row["plan"]["denominator"]), (1, 1))
        self.assertEqual(row["passed"]["state"], "complete" if row["passed"]["numerator"] else "incomplete")
        self.assertEqual(row["excluded"]["count"], 1)

    def test_zero_applicable_denominator_has_no_rate(self):
        m = model()
        m.by_kind["VerificationObligation"][0]["applicability"] = "NA"
        m.by_kind["VerificationObligation"][0]["reviewId"] = "REV-NA"
        m.reviews["OB-0"] = dict(id="REV-NA", decision="approved")
        m.records["REQ"]["acceptance"] = m.records["REQ"]["acceptance"][:2]
        m.by_kind["Requirement"][0]["acceptance"] = m.records["REQ"]["acceptance"]
        cell = dashboard(m)["total"]["plan"]
        self.assertIsNone(cell["percent"])
        self.assertEqual(cell["state"], "unknown")

    def test_run_filter_and_scope_digest(self):
        m = model()
        base = dashboard(m)
        self.assertEqual(base["runs"], ["R1"])
        selected = dashboard(m, "R1")
        self.assertNotEqual(base["scopeDigest"], selected["scopeDigest"])
        with self.assertRaises(ValueError):
            dashboard(m, "NOPE")

    def test_synthetic_run_is_excluded_and_unmeasured_is_not_zero(self):
        m = model()
        m.by_kind["EvidenceRun"][0]["provenance"] = "synthetic"
        data = dashboard(m)
        self.assertEqual(data["runs"], [])
        self.assertEqual(data["measured"], dict(count=0, state="not_measured"))
        self.assertEqual(data["total"]["passed"]["numerator"], None)


if __name__ == "__main__":
    unittest.main()
