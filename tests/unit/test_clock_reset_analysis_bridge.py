import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.core.clock_reset_analysis_bridge import analyze_clock_reset_records


class ClockResetAnalysisBridgeTest(unittest.TestCase):
    def setUp(self):
        base = dict(snapshotId="S", profileId="P", instancePath=["top"], reviewState="candidate")
        def clock(ident, ref):
            return dict(base, id=ident, kind="ClockDomain", clockRef=ref, edge="rising",
                        clockKind="unknown", sourceRef="SDC", frequencyRange="unknown",
                        modeRefs=["func"], stopPolicy="unknown", anchors=[dict(anchorId="A")])
        self.records = [clock("C1", "a"), clock("C2", "b"),
            dict(base, id="X", kind="CrossingIntent", sourceEndpoint="a.q", destinationEndpoint="b.d",
                 transferKind="handshake", syncMethod="2ff", stages=2, stabilityWindow="unknown",
                 pulseInterval="unknown", resetRelation="unknown", clockStopPolicy="unknown"),
            dict(base, id="R", kind="ResetDomain", signalRef="rst", polarity="low", assertion="async",
                 deassertion="sync", targetClockRefs=["b"], syncStages=2, minWidth="unknown",
                 releaseCondition="unknown", anchors=[dict(anchorId="A")])]
        self.facts = {
            "X": dict(snapshot="S", profile="P", mode="func", sourceRef="RTL-X",
                      rtlStages=3, structure=["req_ack"], width=8),
            "R": dict(snapshot="S", profile="P", mode="func", sourceRef="RTL-R", targetEdge="posedge",
                      targetClockStates={"b": dict(edge="posedge", edgesSinceRelease=1)})}

    def analyze(self, **changes):
        return analyze_clock_reset_records(self.records, **dict(dict(snapshot="S", profile="P",
                                            mode="func", rtl_facts=self.facts), **changes))

    def test_structure_reset_and_no_safety_claim(self):
        result = self.analyze()
        crossing = result["crossings"][0]
        self.assertEqual(crossing["synchronizer"]["structureMatch"], "mismatch")
        self.assertEqual(crossing["coherence"]["coherence"], "coherent")
        self.assertEqual(crossing["synchronizer"]["safety"], "not_proven")
        self.assertEqual(result["resets"][0]["completion"], "pending")
        self.assertEqual(result["relations"][0]["relation"], "unknown")

    def test_mixed_scope_is_not_structural_evidence(self):
        self.facts["X"]["profile"] = "other"
        result = self.analyze()
        self.assertEqual(result["crossings"][0]["synchronizer"]["structureMatch"], "unknown")
        self.assertEqual(result["diagnostics"][0]["code"], "rtl_fact_scope_mismatch")
        self.assertEqual(self.analyze(snapshot="S2")["crossings"], [])

    def test_evidence_scope_and_mode(self):
        result = self.analyze(evidence=[dict(crossingId="X", category="cdc", snapshot="S2",
                                             profile="P", mode="func", tool="T")])
        self.assertEqual(result["evidence"][0]["status"], "rejected")
        self.assertFalse(result["approved"])

    def test_gating_requires_scoped_source(self):
        gating = dict(id="G", kind="icg", snapshot="S", profile="P", mode="func", sourceRef="RTL-G",
                      enableSpec="en", rtlEnable="en", testEnableSpec="test", rtlTestEnable="bad")
        result = self.analyze(gating=[gating, dict(gating, profile="other")])
        self.assertEqual(result["gating"][0]["diagnostics"][0]["code"], "testEnableSpec_mismatch")
        self.assertEqual(result["diagnostics"][0]["code"], "gating_scope_or_source_unknown")


if __name__ == "__main__":
    unittest.main()
