import unittest
from unittest.mock import patch

from sael.analysis.solver_task_adapter import execute, execute_reference, _query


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
    def test_expectation_conflict_requires_same_observation_type_and_time(self):
        a = dict(observation='out', type=U8, time=2, value=1)
        b = dict(a, value=2)
        terms = dict(a=lit(BOOL, True), b=lit(BOOL, True), expectations=[a, b])
        query = _query('expectation_conflict', terms)
        self.assertEqual(query['args'][2]['op'], 'ne')
        for change in (dict(observation='other'), dict(type=BOOL), dict(time=3)):
            with self.assertRaises(ValueError):
                _query('expectation_conflict', dict(terms, expectations=[a, dict(b, **change)]))

    def test_consistency_and_query_share_task_deadline(self):
        clock = [10.0]
        budgets = []

        def solve(request):
            budgets.append(request['timeoutMs'])
            clock[0] += 0.6
            return dict(result='SAT' if len(budgets) == 1 else 'UNKNOWN', reason='budget')

        with patch('sael.analysis.solver_task_adapter.monotonic', side_effect=lambda: clock[0]):
            result = execute(task(), solve=solve)
        self.assertEqual(result['status'], 'unknown')
        self.assertEqual(budgets[0], 1000)
        self.assertLessEqual(budgets[1], 400)

    def test_expired_deadline_does_not_start_query(self):
        clock = [10.0]
        calls = []

        def solve(request):
            calls.append(request)
            clock[0] += 1.1
            return dict(result='SAT')

        with patch('sael.analysis.solver_task_adapter.monotonic', side_effect=lambda: clock[0]):
            result = execute(task(), solve=solve)
        self.assertEqual(result['status'], 'timeout')
        self.assertEqual(len(calls), 1)

    def test_invalid_timeout_never_starts_solver(self):
        for timeout in (None, 0, -1, True, 30001):
            result = execute(task(timeoutMs=timeout), solve=lambda _: self.fail('solver started'))
            self.assertEqual(result['status'], 'unsupported')
            self.assertIn('timeoutMs', result['diagnostics'][0])

    def test_referenced_bounded_transition_is_scope_checked(self):
        exprs = {"initial": op("eq", var("x"), lit(U8, 0)),
                 "step": op("eq", var("next.x"), lit(U8, 1)),
                 "target": op("eq", var("x"), lit(U8, 1))}
        transition = dict(snapshotId="SNAP-1", profileId="P-1", stateRefs=["x"],
                          initialExprRef="initial", transitionExprRef="step")
        models = {"model-1": dict(snapshotId="SNAP-1", profileId="P-1", types={"x": U8},
                                  domain=lit(BOOL, True), transitionModels={"T": transition})}
        request = task(kind="reachability", queryExprRef="target", transitionModelRef="T", bound=1)
        result = execute_reference(request, exprs, models)
        self.assertEqual((result["status"], result["depth"]), ("sat", 1), result)
        transition["profileId"] = "other"
        self.assertEqual(execute_reference(request, exprs, models)["diagnostics"], ["TRANSITION_SCOPE_MISMATCH"])
        transition["profileId"] = "P-1"
        del exprs["step"]
        self.assertEqual(execute_reference(request, exprs, models)["diagnostics"], ["TRANSITION_EXPRESSION_UNRESOLVED"])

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
        for refs in ([], [""], [None]):
            rejected = execute(task(assumptions=[dict(assumption, sourceAnchorRefs=refs)]))
            self.assertEqual(rejected["status"], "unsupported")
            self.assertFalse(rejected["executionEvidence"])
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

    def test_z3_matches_exhaustive_enumeration_for_static_kinds(self):
        exprs = [op("lt", var("x"), lit(U8, 4)), op("lt", var("x"), lit(U8, 2)),
                 op("lt", lit(U8, 5), var("x")), op("eq", var("x"), lit(U8, 3))]
        values = range(256)
        for a in exprs:
            for b in exprs:
                pairs = {
                    "overlap": (any(evaluate(a, x) and evaluate(b, x) for x in values), dict(a=a, b=b)),
                    "equivalence": (any(evaluate(a, x) != evaluate(b, x) for x in values), dict(a=a, b=b)),
                    "inclusion": (any(evaluate(a, x) and not evaluate(b, x) for x in values), dict(a=a, b=b)),
                }
                for kind, (exists, terms) in pairs.items():
                    result = execute(task(kind=kind, terms=terms))
                    self.assertEqual(result["status"], "sat" if exists else "unsat", (kind, a, b))
                    self.assertEqual((result["lane"], result["executionEvidence"]), ("solver", False))
        guards = [exprs[0], exprs[1], exprs[2]]
        gap = any(not any(evaluate(g, x) for g in guards) for x in values)
        self.assertEqual(execute(task(kind="gap", terms=dict(guards=guards)))["status"],
                         "sat" if gap else "unsat")

    def test_reference_task_resolves_refs(self):
        result = execute_reference(reference_task(), EXPRS, MODELS)
        self.assertEqual((result["status"], result["witnessReplay"]), ("sat", "CONFIRMED"), result)
        disjoint = execute_reference(reference_task(queryExprRef=["Q-A", "Q-C"]), EXPRS, MODELS)
        self.assertEqual(disjoint["status"], "unsat")

    def test_reference_task_rejects_mixed_scope_and_unresolved_refs(self):
        cases = [
            (reference_task(snapshotId="SNAP-2"), EXPRS, MODELS, "MODEL_SCOPE_MISMATCH"),
            (reference_task(profileId="P-2"), EXPRS, MODELS, "MODEL_SCOPE_MISMATCH"),
            (reference_task(modelDigest="model-2"), EXPRS, MODELS, "MODEL_UNRESOLVED"),
            (reference_task(queryExprRef=["Q-A", "Q-MISSING"]), EXPRS, MODELS, "QUERY_UNRESOLVED"),
            (reference_task(queryExprRef=["Q-A"]), EXPRS, MODELS, "QUERY_ARITY_MISMATCH"),
            (reference_task(kind="invariant_bounded"), EXPRS, MODELS, "QUERY_ARITY_MISMATCH"),
        ]
        for request, exprs, models, reason in cases:
            result = execute_reference(request, exprs, models)
            self.assertEqual((result["status"], result["diagnostics"]), ("unsupported", [reason]), request)
            self.assertEqual(result["executionEvidence"], False)


EXPRS = {"Q-A": op("lt", var("x"), lit(U8, 4)), "Q-B": op("lt", var("x"), lit(U8, 2)),
         "Q-C": op("lt", lit(U8, 5), var("x"))}
MODELS = {"model-1": dict(snapshotId="SNAP-1", profileId="P-1", types={"x": U8}, domain=lit(BOOL, True))}


def reference_task(**changes):
    base = dict(id="TASK-R", snapshotId="SNAP-1", profileId="P-1", modelDigest="model-1",
                adapterVersion="candidate-1", kind="overlap", assumptions=[],
                queryExprRef=["Q-A", "Q-B"], timeoutMs=1000, resourceLimit=100000)
    return dict(base, **changes)


def evaluate(expr, x):
    name = expr["op"]
    if name == "var":
        return x
    if name == "lit":
        return expr["value"]
    args = [evaluate(arg, x) for arg in expr["args"]]
    if name == "lt":
        return args[0] < args[1]
    if name == "eq":
        return args[0] == args[1]
    if name == "and":
        return all(args)
    if name == "or":
        return any(args)
    if name == "not":
        return not args[0]
    raise ValueError(name)


if __name__ == "__main__":
    unittest.main()
