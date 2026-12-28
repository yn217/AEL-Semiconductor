from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from coverage_drilldown import export_csv, metric_members, scope_digest, member_page
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_coverage_report import fixture as report_fixture


def fixture():
    model = report_fixture()
    model.snapshot_id = "fixture-snapshot"
    return model


class CoverageDrilldownTest(unittest.TestCase):
    def test_scoped_pages_are_bounded_and_digest_checked(self):
        model = fixture()
        digest = scope_digest(model, requirement_ids=["REQ"])
        first = member_page(model, "plan", requirement_ids=["REQ"], expected_digest=digest, limit=1)
        self.assertEqual(len(first["members"]), 1)
        self.assertEqual(first["nextOffset"], 1)
        second = member_page(model, "plan", requirement_ids=["REQ"], expected_digest=digest, offset=1, limit=1)
        self.assertNotEqual(first["members"], second["members"])
        with self.assertRaises(ValueError):
            member_page(model, "plan", expected_digest=digest)
        from coverage_report import dashboard
        row = dashboard(model)["rows"][0]
        self.assertEqual(row["scopeDigest"], scope_digest(model, requirement_ids=[row["id"]]))

    def test_unapproved_pattern_is_not_presented_as_evidence(self):
        model = fixture()
        model.reviews.pop("TR-V")
        member = next(m for m in metric_members(model, "plan")["members"] if m["obligationId"] == "OB-0")
        self.assertFalse(member["met"])
        self.assertEqual(member["checkpoints"], [])

    def test_members_link_to_checkpoint_and_compare(self):
        data = metric_members(fixture(), "passed")
        by_ob = {m["obligationId"]: m for m in data["members"]}
        self.assertTrue(by_ob["OB-0"]["met"])
        self.assertEqual(by_ob["OB-0"]["checkpoints"], [dict(patternId="PAT", checkpointId="CP")])
        self.assertEqual(by_ob["OB-0"]["compare"], dict(requirementId="REQ", obligationId="OB-0"))
        self.assertFalse(by_ob["OB-1"]["inDenominator"])
        self.assertTrue(by_ob["None"]["unknown"] if "None" in by_ob else by_ob[None]["unknown"])
        self.assertEqual(data["unknownCount"], 1)
        self.assertEqual(data["denominatorBreakdown"], dict(applicable=1, na=1, undecided=1))
        self.assertIsNone(data["rate"]["denominator"])
        self.assertIsNone(data["rate"]["percent"])

    def test_digest_tracks_filters_and_rejects_stale(self):
        model = fixture()
        base = scope_digest(model)
        from coverage_report import dashboard
        self.assertEqual(dashboard(model)["scopeDigest"], base)
        other = fixture()
        other.snapshot_id = "different-snapshot"
        self.assertNotEqual(scope_digest(other), base)
        self.assertNotEqual(base, scope_digest(model, "R1"))
        self.assertNotEqual(base, scope_digest(model, requirement_ids={"REQ"}))
        self.assertEqual(scope_digest(model, requirement_ids=["B", "A"]), scope_digest(model, requirement_ids=["A", "B"]))
        with self.assertRaises(ValueError):
            metric_members(model, "plan", "R1", expected_digest=base)
        self.assertEqual(metric_members(model, "plan", expected_digest=base)["scopeDigest"], base)

    def test_invalid_metric_and_empty_denominator(self):
        model = fixture()
        with self.assertRaises(ValueError):
            metric_members(model, "bogus")
        model.by_kind["Requirement"] = []
        data = metric_members(model, "passed")
        self.assertEqual(data["members"], [])
        self.assertIsNone(data["rate"]["percent"])
        self.assertIn("# denominator,\n", export_csv(model, "passed"))

    def test_csv_carries_scope_and_denominator_breakdown(self):
        model = fixture()
        text = export_csv(model, "passed")
        self.assertIn(f"# scopeDigest,{scope_digest(model)}", text)
        for line in ("# denominator,\n", "# denominator.applicable,1",
                     "# denominator.na,1", "# denominator.undecided,1", "# unknownCount,1"):
            self.assertIn(line, text)

    def test_other_profile_run_is_rejected(self):
        with self.assertRaises(ValueError):
            metric_members(fixture(), "passed", "NOPE")


if __name__ == "__main__":
    unittest.main()
