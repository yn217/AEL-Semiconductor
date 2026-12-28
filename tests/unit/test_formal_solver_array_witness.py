from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.analysis.formal_solver import _solve
from sael.verification.formal_obligations import replay, replay_trace

BOOL = dict(kind="bool")
U8 = dict(kind="bv", width=8, signed=False)
MEM = dict(kind="array", index=U8, value=U8)


def var(name):
    return dict(op="var", name=name)


def lit(value):
    return dict(op="lit", type=U8, value=value)


def op(name, *args):
    return dict(op=name, args=list(args))


class ArrayWitnessTest(unittest.TestCase):
    def test_static_array_witness_can_be_replayed(self):
        query = op("and", op("eq", op("select", var("mem"), lit(1)), lit(7)),
                   op("ne", op("select", var("mem"), lit(2)), lit(7)))
        result = _solve(dict(kind="static", types=dict(mem=MEM), query=query))
        self.assertEqual(result["result"], "SAT")
        self.assertEqual(replay(query, dict(mem=MEM), result["witness"]), "CONFIRMED")
        self.assertIn("default", result["witness"]["mem"])

    def test_array_state_store_transition_replays(self):
        request = dict(kind="bmc", types=dict(mem=MEM), state=["mem"], bound=1,
                       initial=op("eq", op("select", var("mem"), lit(1)), lit(0)),
                       transition=op("eq", var("next.mem"), op("store", var("mem"), lit(1), lit(7))),
                       bad=op("eq", op("select", var("mem"), lit(1)), lit(7)))
        result = _solve(request)
        self.assertEqual((result["result"], result["depth"]), ("SAT", 1))
        self.assertEqual(replay_trace(request, result["witness"]), "CONFIRMED")

    def test_duplicate_or_invalid_array_entries_are_unknown(self):
        query = op("eq", op("select", var("mem"), lit(1)), lit(7))
        invalid = dict(default=0, entries=[dict(index=1, value=7), dict(index=1, value=0)])
        self.assertEqual(replay(query, dict(mem=MEM), dict(mem=invalid)), "UNKNOWN")
