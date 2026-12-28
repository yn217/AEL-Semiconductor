"""SEC-023 independent replay, effective guards and bounded evidence."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import formal_workbench as workbench
from formal_obligations import op, query, replay
from formal_solver import _solve, Unsupported
from formal_workbench import execute_static_batch

BOOL = {"kind": "bool"}
U8 = {"kind": "bv", "width": 8, "signed": False}
S8 = {"kind": "bv", "width": 8, "signed": True}


def var(name):
    return dict(op="var", name=name)


def lit(t, value):
    return dict(op="lit", type=t, value=value)


class FormalEvidenceTests(unittest.TestCase):
    def test_replay_rejects_type_confusion_and_invalid_casts(self):
        self.assertEqual(replay(op("eq", var("x"), lit(U8, 1)), {"x": BOOL}, {"x": True}), "UNKNOWN")
        self.assertEqual(replay(op("not", var("x")), {"x": U8}, {"x": 0}), "UNKNOWN")
        self.assertEqual(replay(var("x"), {"x": BOOL}, {"x": 1}), "UNKNOWN")
        bad = dict(op="extend", type=S8, args=[var("x")])
        self.assertEqual(replay(op("eq", bad, lit(S8, 1)), {"x": U8}, {"x": 1}), "UNKNOWN")
        self.assertEqual(replay(op("lt", var("x"), lit(S8, 0)), {"x": S8}, {"x": -1}), "CONFIRMED")
        self.assertEqual(replay(op("eq", var("x"), lit(U8, 0)), {"x": U8}, {"x": 256}), "UNKNOWN")

    def test_effective_guards_are_used_for_overlap_and_precondition(self):
        terms = dict(a=var("a"), b=var("b"), aHigherPriorityGuards=[var("higher")],
                     effectA=lit(BOOL, True), effectB=lit(BOOL, False), target="accept")
        spec = dict(types=dict(a=BOOL, b=BOOL, higher=BOOL), assumptions=[dict(expression=var("higher"))],
                    approximation="EXACT")
        obligations = [dict(kind="PRIORITY", terms=terms), dict(kind="EFFECT_CONFLICT", terms=terms)]
        results = execute_static_batch(spec, obligations)
        self.assertEqual([r["result"] for r in results], ["UNSAT", "BLOCKED"])
        with self.assertRaises(Unsupported):
            query("EFFECT_CONFLICT", dict(terms, timeA="current", timeB="next"))

    def test_dead_frontier_retains_each_tested_query(self):
        import z3
        request = dict(kind="bmc", types={"s": U8}, state=["s"], bound=4,
                       initial=op("eq", var("s"), lit(U8, 0)),
                       transition=op("and", op("eq", var("s"), lit(U8, 0)),
                                     op("eq", var("next.s"), lit(U8, 1))),
                       bad=lit(BOOL, False))
        result = _solve(request)
        self.assertEqual(result["result"], "UNSAT")
        self.assertEqual(result["firstUnreachableDepth"], 2)
        self.assertEqual([q["depth"] for q in result["smtQueries"]], [0, 1])
        for q in result["smtQueries"]:
            self.assertEqual(q["digest"], hashlib.sha256(q["smtlib"].encode()).hexdigest())
            independent = z3.Solver()
            independent.from_string(q["smtlib"])
            self.assertEqual(independent.check(), z3.unsat)
        self.assertEqual(_solve(dict(request, initial=lit(BOOL, False)))["result"], "BLOCKED")

    def test_solver_change_requires_new_model_revision(self):
        scope = dict(coverageScopeId="scope", snapshotId="s1", profileId="p", generation=1, documents=[])
        spec = dict(types={"a": BOOL}, evidence=[{}], assumptions=[], approximation="EXACT",
                    obligations=[dict(id="f", kind="SAT", origin="EXPLICIT", evidenceRefs=["e"],
                                      terms=dict(condition=var("a")))])
        with tempfile.TemporaryDirectory() as tmp, patch.object(workbench, "bound_evidence", return_value={"e": {}}):
            Path(tmp, ".sael", "coverage").mkdir(parents=True)
            def action(op, actor, payload):
                return workbench.action(tmp, scope, op, actor, "review", payload)
            preview = action("formal-preview", "author", spec)
            dg = action("formal-save", "author", dict(spec=spec, previewDigest=preview["previewDigest"]))["modelDigest"]
            approval = action("formal-approve-preview", "reviewer", dict(modelDigest=dg))
            action("formal-approve", "reviewer", dict(modelDigest=dg, previewDigest=approval["previewDigest"]))
            with patch.object(workbench, "solver_version", return_value="changed"):
                with self.assertRaisesRegex(ValueError, "engine changed"):
                    action("formal-run", "reviewer", dict(modelDigest=dg))
                self.assertEqual(action("formal-page", "reviewer", dict(modelDigest=dg))["items"][0]["result"], "NOT_RUN")


if __name__ == "__main__":
    unittest.main()
