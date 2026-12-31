import unittest
from types import SimpleNamespace
from unittest.mock import patch
from sael.analysis import formal_solver

from formal_solver import solve
from formal_obligations import op, query, replay, replay_trace
from formal_workbench import execute_static_batch

BOOL = {"kind": "bool"}
U8 = {"kind": "bv", "width": 8, "signed": False}
S8 = {"kind": "bv", "width": 8, "signed": True}


def var(n):
    return dict(op="var", name=n)


def lit(t, v):
    return dict(op="lit", type=t, value=v)


class FormalSolverTests(unittest.TestCase):
    def test_batch_limit_and_workbench_partition(self):
        self.assertEqual(solve(dict(kind="batch", queries=[{}] * 129))["result"], "BLOCKED")
        sizes = []
        def fake_solve(request):
            sizes.append(len(request["queries"]))
            return dict(result="BATCH", items=[{}] * sizes[-1]) if len(sizes) == 1 else dict(result="BLOCKED")
        spec = dict(types=dict(a=BOOL), assumptions=[], approximation="EXACT")
        obligations = [dict(kind="SAT", terms=dict(condition=var("a")))] * 128
        with patch("sael.verification.formal_workbench.solve", side_effect=fake_solve):
            result = execute_static_batch(spec, obligations)
        self.assertEqual(sizes, [128, 1])
        self.assertTrue(all(r["result"] == "BLOCKED" for r in result))
    def test_ignored_expression_fields_are_rejected_in_solver_and_replay(self):
        malformed = dict(op='var', name='x', args=[lit(BOOL, False)])
        compiler = formal_solver.Compiler({'x': BOOL})
        with self.assertRaises(formal_solver.Unsupported):
            compiler.boolean(malformed, compiler.env())
        self.assertEqual(replay(malformed, {'x': BOOL}, {'x': True}), 'UNKNOWN')
        with self.assertRaises(formal_solver.Unsupported):
            compiler.boolean(dict(op='and', args='x'), compiler.env())

    def test_bmc_preserves_unknown_reason_before_popping_query(self):
        import z3
        original = z3.Solver

        class TimedQuerySolver:
            def __init__(self):
                self.solver = original()
                self.checks = 0
                self.popped = False

            def __getattr__(self, name):
                return getattr(self.solver, name)

            def check(self):
                self.checks += 1
                return z3.unknown if self.checks == 2 else self.solver.check()

            def reason_unknown(self):
                return 'canceled' if self.popped else 'timeout'

            def pop(self):
                self.popped = True
                self.solver.pop()

        request = dict(kind='bmc', types={'x': BOOL}, state=['x'], bound=0,
                       initial=lit(BOOL, True), transition=lit(BOOL, True), bad=lit(BOOL, True))
        with patch('z3.Solver', TimedQuerySolver):
            result = formal_solver._solve_query(request)
        self.assertEqual((result['result'], result['reason'], result['unresolvedDepth']), ('TIMEOUT', 'timeout', 0))

    def test_bounded_search_uses_one_deadline_for_all_prefixes(self):
        request = dict(kind='bmc', types={'x': U8}, state=['x'], bound=3, timeoutMs=10,
                       initial=op('eq', var('x'), lit(U8, 0)),
                       transition=op('eq', var('next.x'), op('add', var('x'), lit(U8, 1))),
                       bad=op('eq', var('x'), lit(U8, 3)))
        ticks = iter((0.0, 0.001, 0.011))
        with patch.object(formal_solver, 'time', SimpleNamespace(monotonic=lambda: next(ticks))):
            result = formal_solver._solve(request)
        self.assertEqual((result['result'], result['exploredThrough']), ('TIMEOUT', 0))

    def test_wrap_signed_and_replay(self):
        types = dict(x=U8, y=S8)
        q = op("and", op("eq", var("x"), lit(U8, 255)),
               op("eq", op("add", var("x"), lit(U8, 1)), lit(U8, 0)),
               op("lt", var("y"), lit(S8, 0)))
        r = solve(dict(kind="static", types=types, query=q))
        self.assertEqual(r["result"], "SAT", r)
        self.assertEqual(replay(q, types, r["witness"]), "CONFIRMED")
        r = solve(dict(kind="static", types=types, query=op("eq", var("x"), lit(S8, 0))))
        self.assertEqual(r["result"], "BLOCKED")

    def test_gap_and_unsat(self):
        q = query("GAP", dict(domain=lit(BOOL, True), guards=[var("a"), op("not", var("a"))]))
        self.assertEqual(solve(dict(kind="static", types=dict(a=BOOL), query=q))["result"], "UNSAT")

    def test_dead_end_and_zero_bound(self):
        # State 0 -> 1, and no transition from 1. A longer trace must retain the violation at 1.
        req = dict(kind="bmc", types=dict(s=U8), state=["s"], bound=4,
                   initial=op("eq", var("s"), lit(U8, 0)),
                   transition=op("and", op("eq", var("s"), lit(U8, 0)),
                                 op("eq", var("next.s"), lit(U8, 1))),
                   bad=op("eq", var("s"), lit(U8, 1)))
        r = solve(req)
        self.assertEqual((r["result"], r["depth"]), ("SAT", 1), r)
        self.assertEqual(replay_trace(req, r["witness"]), "CONFIRMED")
        self.assertEqual(solve(dict(req, bound=0))["result"], "UNSAT")

    def test_final_depth_scope(self):
        req = dict(kind="bmc", types=dict(s=U8), state=["s"], bound=1,
                   initial=op("eq", var("s"), lit(U8, 0)),
                   transition=op("eq", var("next.s"), lit(U8, 1)),
                   bad=op("eq", var("s"), lit(U8, 0)))
        self.assertEqual(solve(req)["result"], "SAT")
        self.assertEqual(solve(dict(req, checkScope="FINAL"))["result"], "UNSAT")
        self.assertEqual(solve(dict(req, checkScope="FINAL", transition=lit(BOOL, False)))["result"], "BLOCKED")
        self.assertEqual(solve(dict(req, checkScope="INVALID"))["result"], "BLOCKED")

    def test_unsupported_and_missing_witness(self):
        r = solve(dict(kind="static", types=dict(x=BOOL), query=op("four_state", var("x"))))
        self.assertEqual(r["result"], "BLOCKED")
        self.assertEqual(replay(var("x"), dict(x=BOOL), dict(x=None)), "UNKNOWN")

    def test_batch_vacuity_and_isolation(self):
        spec = dict(types=dict(a=BOOL), assumptions=[], approximation="EXACT")
        obligations = [
            dict(kind="SAT", terms=dict(condition=var("a"))),
            dict(kind="IMPLICATION", terms=dict(a=lit(BOOL, False), b=var("a"))),
            dict(kind="SAT", terms=dict(condition=op("not", var("a"))))]
        results = execute_static_batch(spec, obligations)
        self.assertEqual([r["result"] for r in results], ["SAT", "BLOCKED", "SAT"])


if __name__ == "__main__":
    unittest.main()
