"""#319 isolated, specification-derived acceptance cases for docs/40."""
import json
from datetime import datetime
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import clock_reset_domain as crd
import verification_waiver as waiver

CASES = json.loads((ROOT / "tests/fixtures/clock_reset_acceptance_319.json").read_text(encoding="utf-8"))


def codes(result):
    return [d["code"] for d in result["diagnostics"]]


class ClockResetAcceptance(unittest.TestCase):
    def test_at01_d01_frequency_and_declared_relation(self):
        clocks = [dict(clockRef=c, frequencyHz=100, modes=["func"]) for c in ("A", "B")]
        for case in CASES["relations"]:
            with self.subTest(case=case["case"]):
                relations = [] if case["relation"] is None else [
                    dict(a="A", b="B", mode="func", relation=case["relation"])]
                result = crd.check_domain_relations(clocks, relations)[0]
                self.assertTrue(result["sameFrequency"])
                self.assertEqual(result["relation"], case["expected"])

    def test_at02_d02_stage_comparison(self):
        for case in CASES["stages"]:
            with self.subTest(case=case["case"]):
                result = crd.check_synchronizer(dict(specStages=case["spec"], rtlStages=case["rtl"]))
                self.assertEqual(result["structureMatch"], case["expected"])
                self.assertEqual(codes(result), case["codes"])
                self.assertEqual(result["safety"], "not_proven")

    def test_at03_multibit_coherence(self):
        for case in CASES["coherence"]:
            with self.subTest(case=case["case"]):
                self.assertEqual(crd.check_coherence(case["input"])["coherence"], case["expected"])

    def test_d03_pulse_width(self):
        for case in CASES["pulse"]:
            with self.subTest(case=case["case"]):
                self.assertEqual(crd.check_pulse(case["input"])["guarantee"], case["expected"])

    def test_at04_at09_d04_reset_uses_each_clock_edges(self):
        for case in CASES["reset"]:
            with self.subTest(case=case["case"]):
                states = {c: dict(edge="posedge", edgesSinceRelease=n) for c, n in case["edges"].items()}
                result = crd.check_reset_deassert(dict(syncStages=2, targetClockRefs=["A", "B"],
                                                       targetEdge="posedge", targetClockStates=states))
                self.assertEqual(result["completion"], case["expected"])
                self.assertEqual(result["targets"], case["targets"])

    def test_at05_reconvergence(self):
        for case in CASES["reconvergence"]:
            with self.subTest(case=case["case"]):
                syncs = [dict(id=str(i), sinks=[sink]) for i, sink in enumerate(case["sinks"])]
                self.assertEqual(crd.check_reconvergence(dict(synchronizers=syncs))["reconvergence"], case["expected"])

    def test_at06_evidence_scope(self):
        crossing = dict(id="C1", snapshot="S1", mode="func", profile="p1")
        for case in CASES["evidence"]:
            for category in ("cdc", "sta"):
                with self.subTest(case=case["case"], category=category):
                    evidence = dict(crossingId="C1", category=category, snapshot=case["snapshot"],
                                    mode=case["mode"], profile=case["profile"])
                    result = crd.reconcile_evidence([crossing], [evidence])[0]
                    self.assertEqual(result["status"], case["expected"])
                    self.assertEqual(codes(result), case["codes"])

    def test_at07_d05_waiver_scope_and_expiry(self):
        # The waiver contract represents mode as profileId and version as semantic digest.
        w = dict(id="W1", ruleId="R1", targetId="C1", targetDigest="v1", profileId="func",
                 revision=1, expiresAt="2026-12-23T00:00:00Z", category="not_applicable", approvalRef="A1")
        approval = dict(id="A1", status="approved", waiverId="W1", revision=1,
                        approver="reviewer", category="not_applicable")
        for case in CASES["waivers"]:
            with self.subTest(case=case["case"]):
                target = dict(id="C1", ruleId="R1", profileId=case["profile"], digest=case["digest"])
                result = waiver.check_waiver(w, target, datetime.fromisoformat(case["now"].replace("Z", "+00:00")), [approval])
                self.assertEqual(result["state"], case["expected"])
                self.assertEqual(result["reasons"], case["reasons"])

    def test_at08_at09_view_navigation(self):
        result = subprocess.run(["node", str(ROOT / "tests/clock_reset_acceptance_319.test.mjs")],
                                capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
