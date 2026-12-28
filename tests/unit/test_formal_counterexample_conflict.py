from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from formal_report import gate, normalize_report


class FormalCounterexampleConflictTest(unittest.TestCase):
    def test_proof_claim_with_counterexample_is_not_counted(self):
        for status, depth, scope in (("proven", None, "unbounded"), ("bounded_pass", 4, "bounded")):
            with self.subTest(status=status):
                entry = dict(taskRef="T", propertyRef="P1", toolStatus=status, depth=depth, provenance="tool",
                             vacuous=False, coverReached=True, assumptions=[dict(id="A", satisfiable=True)],
                             counterexample=dict(violatedProperty="P1", initialState="reset",
                                                 steps=[dict(step=1, domain="clk", signals=[dict(symbol="x", value=1)])]))
                report = normalize_report(dict(kind="formal", snapshotId="S", profileId="P", results=[entry]), "S", "P")
                result = report["results"][0]
                self.assertEqual(report["counts"], {})
                self.assertFalse(result["countable"])
                self.assertEqual(result["acceptance"], "blocked")
                self.assertIn("proof_counterexample_conflict", result["blocking"])
                self.assertEqual(gate(result, scope), "incomplete")
                self.assertEqual(result["counterexample"]["violatedProperty"], "P1")
