from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.analysis.formal_solver import _solve
from sael.verification.formal_obligations import replay_trace

BOOL = dict(kind="bool")
U8 = dict(kind="bv", width=8, signed=False)


def var(name):
    return dict(op="var", name=name)


def lit(kind, value):
    return dict(op="lit", type=kind, value=value)


def eq(left, right):
    return dict(op="eq", args=[left, right])


class FormalWitnessCompletionTest(unittest.TestCase):
    def test_bmc_witness_has_concrete_scalar_values_for_unused_symbols(self):
        request = dict(kind="bmc", types=dict(s=U8, unused=BOOL), state=["s"], bound=2,
                       initial=eq(var("s"), lit(U8, 0)),
                       transition=eq(var("next.s"), lit(U8, 1)),
                       bad=eq(var("s"), lit(U8, 1)))
        result = _solve(request)
        self.assertEqual((result["result"], result["depth"]), ("SAT", 1))
        self.assertTrue(all(type(frame["unused"]) is bool for frame in result["witness"]))
        self.assertEqual(result["modelCompletion"], [dict(time=0, symbol="unused"), dict(time=1, symbol="unused")])
        self.assertEqual(replay_trace(request, result["witness"]), "CONFIRMED")

    def test_static_completion_is_recorded(self):
        result = _solve(dict(kind="static", types=dict(a=BOOL, unused=U8), query=var("a")))
        self.assertEqual(result["result"], "SAT")
        self.assertEqual(result["modelCompletion"], ["unused"])
        self.assertIs(type(result["witness"]["unused"]), int)
