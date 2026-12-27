import unittest

from sael.analysis.solver_task_adapter import execute


BOOL = {"kind": "bool"}
U8 = {"kind": "bv", "width": 8, "signed": False}


def var(name):
    return dict(op="var", name=name)


def lit(type_, value):
    return dict(op="lit", type=type_, value=value)


def op(name, *args):
    return dict(op=name, args=list(args))


def task(**changes):
    base = dict(id="TASK-1", snapshotId="SNAP-1", profileId="P-1", modelDigest="model-1",
                adapterVersion="candidate-1", kind="satisfiability", types={"x": U8},
                domain=lit(BOOL, True), assumptions=[], terms=dict(condition=op("eq", var("x"), lit(U8, 3))),
                timeoutMs=1000, resourceLimit=100000)
    return dict(base, **changes)


class SolverTaskAdapterTests(unittest.TestCase):
    def test_sat_and_bounded_dead_end(self):
        result = execute(task())
        self.assertEqual(result["status"], "sat", result)
        self.assertEqual(result["witness"][0]["values"][0], dict(id="x", type=U8, value=3))
        self.assertEqual(result["assumptionStatus"], "consistent")
        self.assertEqual(result["witnessReplay"], "CONFIRMED")
        model = dict(state=["x"], initial=op("eq", var("x"), lit(U8, 0)),
                     transition=op("and", op("eq", var("x"), lit(U8, 0)),
                                   op("eq", var("next.x"), lit(U8, 1))))
        request = task(kind="reachability", transitionModel=model, bound=3,
                       target=op("eq", var("x"), lit(U8, 1)))
        reached = execute(request)
        self.assertEqual((reached["status"], reached["depth"]), ("sat", 1), reached)
        self.assertEqual([f["time"] for f in reached["witness"]], [0, 1])
        self.assertEqual(reached["witnessReplay"], "CONFIRMED")
        missed = execute(dict(request, bound=0))
        self.assertEqual((missed["status"], missed["interpretation"]), ("unsat", "bounded_no_witness"))

    def test_inconsistent_assumptions_and_unsupported(self):
        assumption = dict(id="A", origin="spec", sourceAnchorRefs=["ANC-1"], reviewState="approved",
                          expression=lit(BOOL, False))
        result = execute(task(assumptions=[assumption]))
        self.assertEqual((result["status"], result["assumptionStatus"]), ("unknown", "inconsistent"))
        self.assertEqual(execute(task(assumptions=[dict(assumption, reviewState="proposed")]))["status"],
                         "unsupported")
        self.assertEqual(execute(task(terms=dict(condition=op("four_state", var("x")))))["status"],
                         "unsupported")

    def test_timeout_unknown_and_error_are_not_unsat(self):
        for raw, expected in [("TIMEOUT", "timeout"), ("UNKNOWN", "unknown"), ("ERROR", "error")]:
            calls = iter([dict(result="SAT", solver="test"), dict(result=raw, reason="budget")])
            result = execute(task(), solve=lambda _: next(calls))
            self.assertEqual(result["status"], expected)
            self.assertEqual(result["diagnostics"], ["budget"])

    def test_directional_inclusion_and_empty_gap(self):
        a = op("lt", var("x"), lit(U8, 4))
        b = op("lt", var("x"), lit(U8, 8))
        self.assertEqual(execute(task(kind="inclusion", terms=dict(a=a, b=b)))["status"], "unsat")
        self.assertEqual(execute(task(kind="inclusion", terms=dict(a=b, b=a)))["status"], "sat")
        self.assertEqual(execute(task(kind="gap", terms=dict(guards=[])))["status"], "sat")


if __name__ == "__main__":
    unittest.main()
