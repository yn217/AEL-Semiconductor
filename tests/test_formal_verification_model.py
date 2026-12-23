import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import formal_verification_model as fv  # noqa: E402

TASK = {"propertyRef": "P1", "instanceRef": "top.u_fifo", "snapshotId": "S1", "profileId": "default",
        "engine": "eng@1.0", "modelDigest": "sha256:aa", "assumptionRefs": ["A1"], "cutpointRefs": [],
        "blackboxRefs": [], "initialStateRef": "RST1", "bound": 32, "timeLimit": 60}
ASSUMPTION = {"expressionRef": "E1", "sourceAnchors": ["spec#L1"], "origin": "manual", "reviewRef": "R1"}
RESULT = {"taskRef": "T1", "toolStatus": "PASS", "normalizedStatus": "bounded_no_cex", "proofScope": "depth",
          "depth": 32, "diagnostics": []}


def mut(base, **kw):
    d = copy.deepcopy(base)
    for k, v in kw.items():
        if v is KeyError:
            d.pop(k, None)
        else:
            d[k] = v
    return d


class FormalVerificationModelTest(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(fv.validate_task(TASK), [])
        self.assertEqual(fv.validate_task(mut(TASK, bound=KeyError)), [])
        self.assertEqual(fv.validate_assumption(ASSUMPTION), [])
        self.assertEqual(fv.validate_result(RESULT), [])

    def test_task_errors(self):
        for field in fv.TASK_REQUIRED:
            self.assertTrue(fv.validate_task(mut(TASK, **{field: KeyError})), field)
        for bad in (mut(TASK, extra=1), mut(TASK, engine=" "), mut(TASK, timeLimit=0), mut(TASK, timeLimit=True),
                    mut(TASK, bound=-1), mut(TASK, bound=1.5), mut(TASK, assumptionRefs=["A", "A"]),
                    mut(TASK, cutpointRefs="x"), None):
            self.assertTrue(fv.validate_task(bad), bad)

    def test_assumption_errors(self):
        for field in fv.ASSUMPTION_REQUIRED:
            self.assertTrue(fv.validate_assumption(mut(ASSUMPTION, **{field: KeyError})), field)
        self.assertTrue(fv.validate_assumption(mut(ASSUMPTION, sourceAnchors=[])))
        self.assertTrue(fv.validate_assumption(mut(ASSUMPTION, origin="")))

    def test_result_statuses(self):
        for s in fv.NORMALIZED_STATUSES:
            r = mut(RESULT, normalizedStatus=s)
            self.assertEqual(fv.validate_result(r), [], s)
        self.assertTrue(fv.validate_result(mut(RESULT, normalizedStatus="passed")))
        self.assertTrue(fv.validate_result(mut(RESULT, depth=KeyError)))
        self.assertTrue(fv.validate_result(mut(RESULT, depth=-1)))
        self.assertTrue(fv.validate_result(mut(RESULT, diagnostics="x")))
        self.assertEqual(fv.validate_result(mut(RESULT, normalizedStatus="timeout", depth=KeyError)), [])

    def test_bounded_is_not_proof(self):
        self.assertFalse(fv.is_unbounded_proof(RESULT))
        self.assertTrue(fv.is_unbounded_proof(mut(RESULT, normalizedStatus="proven", depth=KeyError)))
        for s in ("unknown", "timeout", "error", "canceled", "falsified"):
            self.assertFalse(fv.is_unbounded_proof(mut(RESULT, normalizedStatus=s)))

    def test_effective_status_never_decided_on_bad_input(self):
        self.assertEqual(fv.effective_status(TASK, "T1", RESULT), "bounded_no_cex")
        self.assertEqual(fv.effective_status(TASK, "T2", RESULT), "unknown")
        self.assertEqual(fv.effective_status(TASK, "T1", mut(RESULT, depth=33)), "unknown")
        self.assertEqual(fv.effective_status(TASK, "T1", mut(RESULT, normalizedStatus="passed")), "unknown")
        self.assertEqual(fv.effective_status(mut(TASK, snapshotId=""), "T1", RESULT), "unknown")
        self.assertEqual(fv.effective_status(TASK, "T1", mut(RESULT, normalizedStatus="timeout")), "timeout")

    def test_scope(self):
        self.assertTrue(fv.same_scope(TASK, TASK))
        self.assertFalse(fv.same_scope(TASK, mut(TASK, snapshotId="S2")))
        self.assertFalse(fv.same_scope(TASK, mut(TASK, profileId="other")))

    def test_other_snapshot_or_profile_is_unknown(self):
        self.assertEqual(fv.effective_status(TASK, "T1", RESULT, "S1", "default"), "bounded_no_cex")
        self.assertEqual(fv.effective_status(TASK, "T1", RESULT, snapshot_id="S2"), "unknown")
        self.assertEqual(fv.effective_status(TASK, "T1", RESULT, profile_id="other"), "unknown")
        self.assertEqual(fv.effective_status(TASK, "T1", mut(RESULT, normalizedStatus="proven", depth=KeyError),
                                             "S2", "default"), "unknown")
        self.assertTrue(fv.check_result_for_task(TASK, "T1", RESULT, "S2", "other").__len__() == 2)

    def test_solver_data_is_not_proof_data(self):
        solver_result = {"taskId": "T1", "status": "unsat", "scope": "condition_only", "assumptionStatus": "consistent",
                         "diagnostics": [], "elapsedMs": 5, "inputDigest": "sha256:bb", "solverVersion": "s@1"}
        self.assertTrue(fv.is_solver_result(solver_result))
        self.assertFalse(fv.is_solver_result(RESULT))
        self.assertTrue(fv.validate_result(solver_result))
        self.assertTrue(fv.validate_result(mut(RESULT, solverVersion="s@1")))
        self.assertFalse(fv.is_unbounded_proof(mut(solver_result, normalizedStatus="proven")))
        solver_task = {"id": "X", "kind": "reachability", "snapshotId": "S1", "profileId": "default",
                       "modelDigest": "sha256:aa", "queryExprRef": "Q", "timeoutMs": 10}
        self.assertTrue(fv.is_solver_task(solver_task))
        self.assertTrue(fv.validate_task(solver_task))
        self.assertTrue(fv.validate_task(mut(TASK, kind="satisfiability")))
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "c.json"
            p.write_text(json.dumps({"solverResults": [solver_result]}), encoding="utf-8")
            self.assertTrue(fv.load_candidate(p)[1])
            p.write_text(json.dumps({"results": [solver_result]}), encoding="utf-8")
            self.assertTrue(fv.load_candidate(p)[1])

    def test_schema_matches_module(self):
        schema = json.loads((ROOT / "contracts" / "schemas" / "formal-verification-candidate.schema.json").read_text(encoding="utf-8"))
        d = schema["$defs"]
        self.assertEqual(d["proofResult"]["properties"]["normalizedStatus"]["enum"], list(fv.NORMALIZED_STATUSES))
        self.assertEqual(set(d["proofTask"]["required"]), set(fv.TASK_REQUIRED))
        self.assertEqual(set(d["proofTask"]["properties"]), set(fv.TASK_REQUIRED) | set(fv.TASK_OPTIONAL))
        self.assertEqual(set(d["assumption"]["required"]), set(fv.ASSUMPTION_REQUIRED))
        self.assertEqual(set(d["proofResult"]["properties"]), set(fv.RESULT_REQUIRED) | set(fv.RESULT_OPTIONAL))
        try:
            import jsonschema
        except ImportError:
            return
        v = jsonschema.Draft202012Validator(schema)
        self.assertEqual(list(v.iter_errors({"tasks": [TASK], "assumptions": [ASSUMPTION], "results": [RESULT]})), [])
        self.assertTrue(list(v.iter_errors({"results": [mut(RESULT, depth=KeyError)]})))

    def test_load_candidate(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "c.json"
            p.write_text(json.dumps({"tasks": [TASK], "assumptions": [ASSUMPTION], "results": [RESULT]}), encoding="utf-8")
            self.assertEqual(fv.load_candidate(p)[1], [])
            p.write_text(json.dumps({"tasks": [mut(TASK, engine="")], "results": "x"}), encoding="utf-8")
            self.assertEqual(len(fv.load_candidate(p)[1]), 2)


if __name__ == "__main__":
    unittest.main()
