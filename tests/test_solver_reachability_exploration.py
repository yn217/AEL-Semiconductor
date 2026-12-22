import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import exploration_pruning as ep
import high_order_exploration as h
import integer_partitions as ip


def fifo():
    return ip.propose(axis="occupancy", lower="0", upper="8", boundaries=["0", "1", "7", "8"],
                      comparisons=[dict(operator="<", constant="2"), dict(operator=">=", constant="7"),
                                   dict(operator="==", constant="8")], context={})


class Tests(unittest.TestCase):
    def test_fifo_counts(self):
        parts = fifo()["partitions"]
        self.assertEqual([(p["lower"], p["upper"]) for p in parts],
                         [("0", "0"), ("1", "1"), ("2", "6"), ("7", "7"), ("8", "8")])
        self.assertEqual(len(parts) * 2 ** 3, 40)
        self.assertEqual(9 * 2 ** 3, 72)

    def test_integer_errors(self):
        with self.assertRaises(ValueError):
            ip.propose(axis="x", lower="5", upper="4", comparisons=[], boundaries=[], context={})
        r = ip.propose(axis="x", lower="0", upper="3", comparisons=[dict(operator="<", constant="99")],
                       boundaries=[], context={})
        self.assertEqual(len(r["partitions"]), 1)

    def test_skeleton_counts_and_transactions(self):
        self.assertEqual(h.skeleton_count("simultaneous_k", 3, 4, 6), 15)
        self.assertEqual(h.skeleton_count("simultaneous_k", 0, 4, 6), 0)
        self.assertEqual(h.transaction_identities(3), ["000", "001", "010", "011", "012"])
        self.assertEqual(h.transaction_identity_count(4), 15)

    def test_priority_order(self):
        out = ep.order_branches([dict(key="b", category="other"),
                                 dict(key="z", category="reset_error_intervention"),
                                 dict(key="a", category="reset_error_intervention"),
                                 dict(key="c", category="explicit_requirement")])
        self.assertEqual([b["key"] for b in out], ["c", "a", "z", "b"])
        with self.assertRaises(ValueError):
            ep.order_branches([dict(key="a", category="bogus")])

    def test_states(self):
        self.assertEqual(ep.classify(structurally_valid=False), "structural_invalid")
        self.assertEqual(ep.classify(inputs_complete=False), "unknown")
        self.assertEqual(ep.classify(solver_result="unsat"), "proven_unsat")
        self.assertEqual(ep.classify(solver_result="timeout"), "unknown")
        self.assertEqual(ep.classify(budget_exhausted=True), "deferred")
        self.assertEqual(ep.classify(), "pending")

    def test_prune_is_candidate_only(self):
        base = dict(state="proven_unsat", assumptions_approved=True, monotone=True, query_digest="d",
                    solver_version="s1", scope="S")
        p = ep.prune_candidate(**base)
        self.assertTrue(p["skipDescendants"])
        self.assertFalse(p["autoApproved"])
        self.assertIsNone(p["proof"]["descendants"])
        for change in (dict(monotone=False), dict(assumptions_approved=False), dict(source="rtl"),
                       dict(state="unknown"), dict(state="deferred")):
            self.assertFalse(ep.prune_candidate(**dict(base, **change))["skipDescendants"])


if __name__ == "__main__":
    unittest.main()
