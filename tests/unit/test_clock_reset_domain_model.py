import copy
import unittest

import clock_reset_model as m

BASE = dict(snapshotId="S1", profileId="default", instancePath=["top"], reviewState="candidate")
GOOD = {
    "ClockDomain": dict(id="CD-1", kind="ClockDomain", clockRef="clk_a", edge="rising", clockKind="unknown",
                        sourceRef="SDC-1", frequencyRange="unknown", modeRefs=["func"], stopPolicy="unknown",
                        anchors=[{"anchorId": "A-1"}], **BASE),
    "ClockRelation": dict(id="CR-1", kind="ClockRelation", a="clk_a", b="clk_b", relation="unknown",
                          phaseConstraint="unknown", mode="func", sourceAnchors=[{"anchorId": "A-1"}], **BASE),
    "ResetDomain": dict(id="RD-1", kind="ResetDomain", signalRef="rst_n", polarity="low", assertion="async",
                        deassertion="sync", targetClockRefs=["clk_a"], syncStages=2, minWidth="unknown",
                        releaseCondition="unknown", anchors=[{"anchorId": "A-2"}], **BASE),
    "CrossingIntent": dict(id="CI-1", kind="CrossingIntent", sourceEndpoint="a.q", destinationEndpoint="b.d",
                           transferKind="unknown", syncMethod="2ff", stages=2, stabilityWindow="unknown",
                           pulseInterval="unknown", resetRelation="unknown", clockStopPolicy="unknown", **BASE),
}
DROP = {"ClockDomain": "stopPolicy", "ClockRelation": "sourceAnchors",
        "ResetDomain": "minWidth", "CrossingIntent": "stages"}


def load(rs, s="S1", p="default"):
    return m.load_clock_reset_records(rs, s, p)


class ClockResetModelTest(unittest.TestCase):
    def test_clock_reference_is_unique_within_instance(self):
        first = copy.deepcopy(GOOD['ClockDomain'])
        second = dict(first, id='CD-2')
        result = load([first, second])
        self.assertEqual(result['records'], [])
        self.assertTrue(all('duplicate clockRef in instance' in r['errors'] for r in result['rejected']))
        second['instancePath'] = ['other']
        self.assertEqual(len(load([first, second])['records']), 2)
        self.assertEqual(len(load([dict(first, edge=1)])['rejected']), 1)

    def test_stage_values_and_input_isolation(self):
        reset = copy.deepcopy(GOOD['ResetDomain'])
        for invalid in (0, -1, True, '2'):
            reset['syncStages'] = invalid
            self.assertEqual(len(load([reset])['rejected']), 1)
        reset['syncStages'] = 'unknown'
        result = load([reset])['records'][0]
        reset['targetClockRefs'].append('clk_b')
        self.assertEqual(result['targetClockRefs'], ['clk_a'])

    def test_all_four_types_load(self):
        out = load(list(GOOD.values()))
        self.assertEqual(len(out["records"]), 4)
        self.assertEqual(out["rejected"], [])

    def test_unknown_is_reported_not_confirmed(self):
        self.assertEqual(m.unknown_fields(GOOD["ClockDomain"]), ["clockKind", "frequencyRange", "stopPolicy"])

    def test_missing_field_rejected_for_each_type(self):
        for kind, rec in GOOD.items():
            bad = copy.deepcopy(rec)
            del bad[DROP[kind]]
            self.assertEqual(len(load([bad])["rejected"]), 1, kind)

    def test_review_state_and_anchor_are_required_for_domains(self):
        for kind in ("ClockDomain", "ResetDomain"):
            bad = copy.deepcopy(GOOD[kind])
            bad["reviewState"] = "approved_by_ai"
            self.assertEqual(len(load([bad])["rejected"]), 1, kind)
            bad = copy.deepcopy(GOOD[kind])
            bad["anchors"] = []
            self.assertEqual(len(load([bad])["rejected"]), 1, kind)
        approved = dict(copy.deepcopy(GOOD["ClockDomain"]), reviewState="approved")
        self.assertEqual(len(load([approved])["records"]), 1)

    def test_snapshot_and_profile_mismatch(self):
        r = list(GOOD.values())
        self.assertEqual(len(load(r, s="S2")["rejected"]), 4)
        self.assertEqual(len(load(r, p="other")["rejected"]), 4)

    def test_bad_id_extra_key_empty_instance_duplicate_nonobject(self):
        a = copy.deepcopy(GOOD["ResetDomain"]); a["id"] = "bad id"
        b = copy.deepcopy(GOOD["ResetDomain"]); b["extra"] = 1
        c = copy.deepcopy(GOOD["ResetDomain"]); c["instancePath"] = []
        out = load([a, b, c, GOOD["ResetDomain"], GOOD["ResetDomain"], "x"])
        self.assertEqual(len(out["records"]), 1)
        self.assertEqual(len(out["rejected"]), 5)
        self.assertIn("duplicate id", out["rejected"][3]["errors"])


if __name__ == "__main__":
    unittest.main()
