import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_loader

PATTERN = {"id": "VP-1", "kind": "VerificationPattern",
           "stimulus": [{"id": "S1"}],
           "expected": [{"id": "CP1", "expected": "wr_accept=0", "observables": ["wr_accept"]},
                        {"id": "CP2", "expected": "TBD", "observables": ["wr_ptr"]}]}


def step(ref, **kw):
    d = {"stepRef": ref, "domainRef": "clk", "eventRef": "e", "offset": 0, "repeat": 1, "dependsOn": []}
    d.update(kw)
    return d


def bind(cp="CP1", **kw):
    d = {"patternRef": "VP-1", "checkpointRef": cp, "signalRefs": [], "phase": "sample",
         "checkerAnchorRefs": [], "expectedOrigin": "spec", "sourceAnchorRefs": []}
    d.update(kw)
    return d


def codes(detail, pattern=PATTERN):
    r = model_loader.inspect_pattern_detail(pattern, detail)
    return r, {d["code"] for d in r["diagnostics"]}


class PatternDetailTests(unittest.TestCase):
    def test_valid_not_executed_and_tbd_stays_draft(self):
        r, c = codes({"stepSchedules": [step("A"), step("B", dependsOn=["A"])],
                      "observationBindings": [bind()]})
        self.assertFalse(r["executable"])
        self.assertEqual(c, {"expected-tbd-draft"})
        self.assertEqual(r["status"], "checked")
        self.assertEqual(PATTERN["expected"][1]["expected"], "TBD")

    def test_cycle_unknown_step_repeat(self):
        _, c = codes({"stepSchedules": [step("A", dependsOn=["B"]), step("B", dependsOn=["A"]),
                                        step("C", dependsOn=["Z"], repeat=0)]})
        self.assertTrue({"dependency-cycle", "unknown-step", "repeat-not-positive"} <= c)

    def test_cross_domain_offset(self):
        _, c = codes({"stepSchedules": [step("A"), step("B", domainRef="other", offset=2, dependsOn=["A"])]})
        self.assertIn("cross-domain-offset", c)

    def test_natural_repeat_is_manual_unknown(self):
        r, _ = codes({"stepSchedules": [step("A", repeat="until full")]})
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(len(r["manualReview"]), 1)

    def test_unsupported_attribute_kept_unknown(self):
        r, _ = codes({"stepSchedules": [step("A", toolOpt=1)], "observationBindings": [bind(extra=1)]})
        self.assertEqual(len(r["unknownAttributes"]), 2)
        self.assertEqual(r["status"], "unknown")

    def test_binding_errors(self):
        _, c = codes({"observationBindings": [bind("NOPE", patternRef="X", phase="")]},
                     {"id": "VP-1", "expected": PATTERN["expected"]})
        self.assertTrue({"pattern-ref-mismatch", "unknown-checkpoint", "expected-time-missing",
                         "observation-only"} <= c)

    def test_stimulus_only(self):
        _, c = codes({"stepSchedules": [step("A")]}, {"id": "VP-1", "stimulus": [{"id": "S1"}]})
        self.assertIn("stimulus-only", c)

    def test_schema_is_valid_json(self):
        p = Path(__file__).resolve().parents[1] / "contracts" / "schemas" / "verification-pattern-detail-candidate.schema.json"
        self.assertIn("stepSchedules", json.loads(p.read_text(encoding="utf-8"))["properties"])


if __name__ == "__main__":
    unittest.main()
