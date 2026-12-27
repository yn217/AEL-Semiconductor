import unittest
from copy import deepcopy

from sael.analysis.bounded_solver import solve
from sael.analysis.solver_reachability import ReachabilityCache


class CacheBindingTests(unittest.TestCase):
    def test_reject_foreign_and_invalid_witness(self):
        task = dict(id="T", kind="satisfiability", snapshotId="S", profileId="P",
                    variables={"x":dict(type="Int", min=0, max=3)},
                    queries=["x == 2"], domain=[], assumptions=[])
        result = solve(task)
        cache = ReachabilityCache()
        self.assertTrue(cache.put(task, result))
        self.assertFalse(cache.put(dict(task, queries=["x == 1"]), result))
        forged = deepcopy(result)
        forged["witness"]["x"] = 1
        self.assertFalse(cache.put(task, forged))
        self.assertFalse(cache.put(task, dict(result, status="timeout")))
