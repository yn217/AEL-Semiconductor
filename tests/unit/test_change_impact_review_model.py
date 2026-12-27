import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import change_impact_review_model as m

CERT = dict(runId="R", oldDigest="a", newDigest="b", scope="s", profile="p", dependencySet=["x"],
            ruleVersion="1", semanticInvariantBasis="r", approval="yn217")


class T(unittest.TestCase):
    def test_impact(self):
        self.assertEqual(m.classify_impact("c", "t", ["c"]), "DIRECT")
        self.assertEqual(m.classify_impact("c", "t", ["c", "m", "t"]), "INDIRECT")
        self.assertEqual(m.classify_impact("c", "t", None), "POTENTIAL")
        self.assertEqual(m.classify_impact("c", "t", None, searched=False), "UNRESOLVED")

    def test_negative(self):
        old = [dict(id="D1", kind="NA", searchScope=["fifo.full"]), dict(id="D2", kind="NA", searchScope=["x"])]
        self.assertEqual(m.negative_decisions_to_research(old, ["fifo.full"]), ["D1"])

    def test_stale_not_fail_and_no_inherit(self):
        r = m.evidence_applicability(dict(runId="R", status="PASS"), invalidated_by=["DEPTH"])
        self.assertEqual(r["applicability"], "STALE")
        self.assertFalse(r["currentPass"])
        self.assertEqual(r["recordedStatus"], "PASS")

    def test_certificate(self):
        run = dict(runId="R", status="PASS", digest="a")
        current = dict(digest="b", scope="s", profile="p", dependencySet=["x"], ruleVersion="1")
        self.assertEqual(m.evidence_applicability(run, certificate=CERT, current=current)["applicability"], "REUSED_APPROVED")
        self.assertFalse(m.evidence_applicability(run, certificate=CERT)["currentPass"])
        self.assertFalse(m.evidence_applicability(run, certificate=CERT, current=dict(current, profile="other"))["currentPass"])
        r = m.evidence_applicability(run, certificate=dict(CERT, unresolvedScope=["u"]), current=current)
        self.assertEqual(r["applicability"], "UNKNOWN")
        self.assertFalse(r["currentPass"])
        self.assertIn("missing:approval", m.validate_certificate({k: v for k, v in CERT.items() if k != "approval"}))

    def test_coverage(self):
        C = [f"c{i}" for i in range(100)]
        r = m.coverage(C, C[:80], C[:60])
        self.assertEqual((r["analysisRate"], r["approvalRate"], len(r["unanalyzed"])), (0.8, 0.6, 20))
        r = m.coverage([], [], [])
        self.assertIsNone(r["analysisRate"])
        self.assertIsNone(r["planRate"])
        r = m.coverage(C, C, C, impact_found=range(500), planned=range(300), frontier_open=True)
        self.assertTrue(r["provisional"])
        self.assertFalse(r["planRateIsComplete"])
        self.assertEqual(len(r["unplanned"]), 200)

    def test_union(self):
        p = m.retest_plan([dict(obligations=["O1", "O2"], config="D16", reason="a"),
                           dict(obligations=["O1"], config="D16", reason="b"),
                           dict(obligations=["O1"], config="D32", reason="a")])
        self.assertEqual(len(p), 3)
        self.assertEqual(p[0]["reasons"], ["a", "b"])


if __name__ == "__main__":
    unittest.main()
