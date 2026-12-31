import unittest

from sael.analysis.chiplet_exploration import AXES
from sael.analysis.chiplet_exploration_preview import preview_chiplet


class ChipletPreviewTest(unittest.TestCase):
    def test_registration_and_scoped_obligations(self):
        facts = sorted({fact for pair in AXES.values() for fact in pair})
        contract = dict(snapshotId="S", profileId="P", links=[dict(id="L", defined=facts)])
        obligations = [dict(id="O", kind="VerificationObligation", snapshotId="S", profileId="P"),
                       dict(id="OLD", kind="VerificationObligation", snapshotId="old", profileId="P")]
        result = preview_chiplet(contract, obligations, snapshot="S", profile="P",
                                 obligation_links={"L/training_x_request": ["O", "OLD"]})
        self.assertEqual(result["exploration"]["counts"]["registered"], 6)
        row = result["exploration"]["rows"][0]
        self.assertEqual(row["obligationRefs"], ["O"])
        self.assertEqual(result["rejected"][0]["id"], "OLD")
        self.assertFalse(result["behaviorVerified"])
        self.assertEqual(preview_chiplet(contract, obligations, snapshot="old", profile="P")["status"], "stale")

    def test_undefined_and_excluded_remain_distinct(self):
        contract = dict(snapshotId="S", profileId="P", links=[dict(id="L", defined=[])])
        result = preview_chiplet(contract, [], snapshot="S", profile="P",
                                 exclusions={"L/degraded_width": dict(reason="excluded", sourceAnchorRefs=["A"])})
        self.assertEqual(result["exploration"]["counts"]["out_of_scope"], 1)
        self.assertEqual(result["exploration"]["counts"]["unknown"], 5)
