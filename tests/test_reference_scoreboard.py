from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reference_scoreboard import assess_independence, classify_evidence, cross_references, runner_decision

MODEL = dict(versionDigest="v2", sharedImplementationDigests=[], derivedFromDut=False, rtlDependencies=[])


class ReferenceScoreboardTest(unittest.TestCase):
    def test_independence(self):
        self.assertEqual(assess_independence(MODEL, ["d1"])["status"], "no_recorded_dependency")
        self.assertFalse(assess_independence(MODEL, [])["independentOracle"])
        shared = assess_independence(dict(MODEL, sharedImplementationDigests=["d1"]), ["d1"])
        self.assertEqual(shared["status"], "risk")
        self.assertEqual(assess_independence(dict(MODEL, derivedFromDut=True), [])["status"], "risk")  # SB-D06
        self.assertEqual(assess_independence(dict(MODEL, rtlDependencies=["rtl/a.sv"]), [])["status"], "risk")
        self.assertEqual(assess_independence({}, [])["status"], "unknown")
        self.assertEqual(assess_independence(dict(MODEL, sharedImplementationDigests=["d2"]), ["d1"])["status"],
                         "no_recorded_dependency")

    def test_evidence_staleness(self):
        ev = dict(status="pass", snapshotId="s", profileId="p", modelVersionDigest="v2")
        check = lambda e, s="s", p="p": classify_evidence(e, MODEL, s, p)["state"]
        self.assertEqual(check(ev), "current")
        self.assertEqual(check(dict(ev, modelVersionDigest="v1")), "stale")
        self.assertTrue(classify_evidence(dict(ev, modelVersionDigest="v1"), MODEL, "s", "p")["kept"])
        self.assertEqual(check(ev, s="t"), "excluded")
        self.assertEqual(check(ev, p="q"), "excluded")
        self.assertEqual(check(dict(ev, demo=True)), "excluded")
        self.assertEqual(check(dict(ev, status="not_run")), "excluded")
        self.assertEqual(check({k: v for k, v in ev.items() if k != "modelVersionDigest"}), "unknown")
        self.assertEqual(classify_evidence(ev, {}, "s", "p")["state"], "unknown")

    def test_cross_references(self):
        entries = [dict(id="F", refs=["M"]), dict(id="M", refs=["S"]), dict(id="S", refs=["E", "A"]),
                   dict(id="E"), dict(id="A", refs=["X"])]
        result = cross_references(entries)
        self.assertEqual(result["links"]["S"], ["A", "E", "M"])
        self.assertEqual(result["links"]["E"], ["S"])
        self.assertEqual(result["dangling"], [dict(source="A", ref="X")])
        self.assertEqual(cross_references([]), dict(links={}, dangling=[]))

    def test_runner(self):
        self.assertFalse(runner_decision(None)["allowed"])
        self.assertFalse(runner_decision(dict(permitted=True, phase="mvp"))["allowed"])
        self.assertFalse(runner_decision(dict(permitted=False, phase="later"))["allowed"])
        self.assertTrue(runner_decision(dict(permitted=True, phase="later"))["allowed"])


if __name__ == "__main__":
    unittest.main()
