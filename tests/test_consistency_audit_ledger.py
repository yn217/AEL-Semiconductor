import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import consistency_audit_ledger as ledger

VEC = json.loads((ROOT / "tests/contracts/continuous-consistency-audit-vectors.json").read_text("utf8"))


def resp(key, result="pass", **kw):
    return dict(dict(key=key, planDigest="p1", attempt=1, inputDigest="d", result=result,
                     fresh=True, evidence=True, review=True), **kw)


def plan(n):
    return {"digest": "p1", "items": {f"K{i:02d}": {"inputDigest": "d", "attempt": 1} for i in range(1, n + 1)}}


class LedgerTest(unittest.TestCase):
    def test_fixed_gate_vectors(self):
        for case in VEC["cases"]:
            out = ledger.gate(case["input"])
            self.assertEqual({k: out[k] for k in case["expected"]}, case["expected"], case["id"])

    def test_52_items_50_responses_leaves_two_and_keeps_failure(self):
        p = plan(52)
        responses = [resp(f"K{i:02d}", "fail" if i == 3 else "pass") for i in range(1, 51)]
        responses.append(resp("K01"))
        out = ledger.aggregate(p, responses)
        self.assertEqual((out["knownTotal"], out["processed"]), (52, 50))
        self.assertEqual(out["pendingKeys"], ["K51", "K52"])
        self.assertEqual(out["requeue"], ["K51", "K52"])
        self.assertEqual(out["rawFailures"], 1)
        self.assertEqual(out["confirmedViolationKeys"], ["K03"])
        self.assertEqual((out["completion"], out["conformance"]), ("partial", "nonconforming"))
        self.assertEqual(out["rejected"], [("K01", "AUD-E08 duplicate_key")])

    def test_all_52_pass_is_complete(self):
        out = ledger.aggregate(plan(52), [resp(f"K{i:02d}") for i in range(1, 53)])
        self.assertEqual((out["completion"], out["conformance"]), ("complete", "scoped_conformant"))

    def test_response_without_evidence_cannot_close_target(self):
        response = resp("K01")
        del response["evidence"]
        out = ledger.aggregate(plan(1), [response])
        self.assertEqual((out["completion"], out["pendingKeys"]), ("partial", ["K01"]))
        self.assertEqual(out["confirmedViolationKeys"], [])

    def test_stale_wrong_plan_unknown_key_rejected(self):
        bad = [dict(resp("K01"), attempt=0), dict(resp("K01"), planDigest="x"),
               dict(resp("K01"), inputDigest="e"), resp("zz"), resp("K01", "maybe")]
        out = ledger.aggregate(plan(1), bad)
        self.assertEqual((out["processed"], len(out["rejected"])), (0, 5))
        self.assertEqual(out["pendingKeys"], ["K01"])
        self.assertEqual(out["conformance"], "indeterminate")

    def test_duplicate_items_counted_once_in_gate(self):
        inp = dict(inventory="closed", knownTotal=1, emptyApproved=False,
                   items=[dict(key="K1", result="fail", fresh=True, evidence=True, review=True)] * 2)
        self.assertEqual(ledger.gate(inp)["rawFailures"], 1)


if __name__ == "__main__":
    unittest.main()
