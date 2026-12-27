import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.analysis.solver_query_scope_candidate import execute_query

BOOL = {"kind": "bool"}
U3 = {"kind": "bv", "width": 3, "signed": False}


def lit(t, value):
    return dict(op="lit", type=t, value=value)


def op(name, *args):
    return dict(op=name, args=list(args))


class QueryScopeCandidateTest(unittest.TestCase):
    def setUp(self):
        self.exprs = dict(a=op("lt", dict(op="var", name="x"), lit(U3, 4)),
                          b=op("lt", lit(U3, 2), dict(op="var", name="x")),
                          yes=lit(BOOL, True), no=lit(BOOL, False))
        self.model = dict(snapshotId="S", profileId="P", types=dict(x=U3), domain=lit(BOOL, True))
        self.task = dict(id="T", kind="expectation_conflict", snapshotId="S", profileId="P",
                         modelDigest="M", adapterVersion="1", assumptions=[], queryExprRef=["a", "b"],
                         timeoutMs=1000, resourceLimit=100000, expectations={
                             "a": dict(observation="out", typeRef="Bool", time=0, valueRef="yes"),
                             "b": dict(observation="out", typeRef="Bool", time=0, valueRef="no")})

    def run_query(self, task=None, model=None):
        return execute_query(task or self.task, self.exprs, {"M": model or self.model})

    def test_conflicting_overlap_and_equal_values(self):
        result = self.run_query()
        self.assertEqual((result["status"], result["assumptionStatus"]), ("sat", "consistent"), result)
        self.assertFalse(result["executionEvidence"])
        same = dict(self.task["expectations"])
        same["b"] = dict(same["b"], valueRef="yes")
        self.assertEqual(self.run_query(dict(self.task, expectations=same))["status"], "unsat")

    def test_different_time_is_not_a_conflict(self):
        different = dict(self.task["expectations"])
        different["b"] = dict(different["b"], time=1)
        result = self.run_query(dict(self.task, expectations=different))
        self.assertEqual(result["status"], "unknown")

    def test_empty_region_and_mixed_profile_do_not_pass(self):
        result = self.run_query(model=dict(self.model, domain=lit(BOOL, False)))
        self.assertEqual((result["status"], result["assumptionStatus"]), ("unknown", "inconsistent"))
        result = self.run_query(model=dict(self.model, profileId="other"))
        self.assertNotIn(result["status"], ("sat", "unsat"))

    def test_empty_gap_and_directional_inclusion(self):
        gap = dict(self.task, kind="gap", queryExprRef=[])
        self.assertEqual(self.run_query(gap)["status"], "sat")
        inclusion = dict(self.task, kind="inclusion", queryExprRef=["a", "b"])
        self.assertEqual(self.run_query(inclusion)["status"], "sat")


if __name__ == "__main__":
    unittest.main()
