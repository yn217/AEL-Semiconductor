from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.analysis.formal_solver import _solve, _solve_many

BOOL = dict(kind="bool")


def var(name):
    return dict(op="var", name=name)


def neg(expr):
    return dict(op="not", args=[expr])


class FormalSolverAssumptionsTest(unittest.TestCase):
    def test_contradictory_assumptions_are_not_query_unsat(self):
        base = dict(types=dict(a=BOOL), assumptions=[var("a"), neg(var("a"))])
        static = _solve(dict(base, kind="static", query=var("a")))
        self.assertEqual((static["result"], static["assumptionStatus"]), ("BLOCKED", "inconsistent"))
        bmc = _solve(dict(base, kind="bmc", state=["a"], bound=0,
                          initial=var("a"), transition=var("a"), bad=var("a")))
        self.assertEqual((bmc["result"], bmc["assumptionStatus"]), ("BLOCKED", "inconsistent"))

    def test_consistent_assumptions_can_make_query_unsat(self):
        result = _solve(dict(kind="static", types=dict(a=BOOL), assumptions=[var("a")], query=neg(var("a"))))
        self.assertEqual((result["result"], result["assumptionStatus"]), ("UNSAT", "consistent"))

    def test_batch_does_not_report_vacuous_unsat_as_query_results(self):
        result = _solve_many(dict(kind="batch", types=dict(a=BOOL), assumptions=[var("a"), neg(var("a"))],
                                  queries=[var("a"), neg(var("a"))]))
        self.assertEqual([item["result"] for item in result["items"]], ["BLOCKED", "BLOCKED"])
        self.assertTrue(all(item["assumptionStatus"] == "inconsistent" for item in result["items"]))
