import tests  # checkout bootstrap
import unittest

from sael.verification import functional_coverage as fc
from sael.verification import coverage_adapter as adapter


BIN = dict(id="B", parentRef="CP", kind="normal", atLeast=2)
MEAS = dict(runId="R", definitionDigest="D", instanceRef="I", binRef="B", hitCount=1, status="measured")
GROUP = dict(id="G", digest="D", coverpointRefs=["CP"], crossRefs=["X"])


class CoverageScope(unittest.TestCase):
    def test_explicit_profile_and_snapshot_cannot_be_counted(self):
        for change, reason in ((dict(profileId="other"), "profile_mismatch"),
                               (dict(snapshotId="old"), "snapshot_mismatch")):
            r = fc.aggregate([BIN], [dict(MEAS, **change)], definition_digest="D", instance_ref="I",
                             profile="P", snapshot_id="S")
            self.assertEqual(r["normal"]["unmeasured"], 1)
            self.assertIsNone(r["normal"]["simpleBinRate"])
            self.assertEqual(r["rejectedMeasurements"][0]["reason"], reason)
        a = fc.aggregate([BIN], [MEAS], definition_digest="D", instance_ref="I", profile="P", snapshot_id="S")
        b = fc.aggregate([BIN], [MEAS], definition_digest="D", instance_ref="I", profile="P", snapshot_id="S2")
        with self.assertRaises(ValueError):
            fc.merge(a, b)

    def test_view_filters_foreign_run_before_selecting_and_excludes_demo(self):
        foreign = dict(MEAS, runId="OTHER", snapshotId="old")
        demo = dict(MEAS, provenance="DEMO", hitCount=9)
        view = fc.CoverageView([GROUP], [BIN], [demo, foreign], snapshot_id="S", profile="P")
        self.assertEqual(view.run_id, "R")
        self.assertEqual(view.rejected[0]["reason"], "snapshot_mismatch")
        self.assertIsNone(view.cell_detail("B", "I")["hitCount"])
        self.assertIsNone(view.denominator("G", "I")["percent"])

    def test_observed_below_goal_is_not_zero_or_checkpoint_pass(self):
        link = dict(id="L", obligationId="O", binRef="B", profileId="P", definitionDigest="D")
        review = dict(decision="approved", linkId="L", profileId="P", definitionDigest="D")
        r = fc.map_obligations([link], [BIN], [MEAS], {"L": review}, profile="P", definition_digest="D")
        self.assertEqual(r["O"]["bins"][0]["observation"], "below_goal")
        self.assertEqual(r["O"]["stimulusObserved"], "observed")
        self.assertFalse(r["O"]["verified"])

    def test_demo_report_never_produces_a_rate(self):
        report = dict(kind="coverage", snapshotId="S", profileId="P", runId="R", provenance="demo",
                      scopes=[dict(definitionDigest="D", instanceRef="I", bins=[BIN], measurements=[MEAS])])
        r = adapter.normalize_report(report, "S", "P")
        self.assertFalse(r["countable"])
        self.assertIsNone(r["scopes"][0]["normal"]["simpleBinRate"])

    def test_cross_coordinate_collision_is_rejected(self):
        bins = [dict(BIN, parentRef="X", coord=[0, 1]), dict(BIN, id="B2", parentRef="X", coord=[0, 1])]
        with self.assertRaises(fc.CoverageError):
            fc.CoverageView([GROUP], bins, [], snapshot_id="S", profile="P")
