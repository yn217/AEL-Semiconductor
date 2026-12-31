import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".."))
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
        self.assertEqual(len(r["partitions"]), 4)

    def test_endpoint_perspectives_are_singled(self):
        r = ip.propose(axis="x", lower="0", upper="5", comparisons=[], boundaries=[], context={})
        self.assertEqual([(p["lower"], p["upper"]) for p in r["partitions"]],
                         [("0", "0"), ("1", "1"), ("2", "3"), ("4", "4"), ("5", "5")])

    def test_diagnose_gap_overlap_outside_empty(self):
        def part(a, b):
            return dict(lower=a, upper=b)
        self.assertEqual(ip.diagnose("0", "8", fifo()["partitions"]), [])
        self.assertEqual(ip.diagnose("0", "8", [part("0", "2"), part("4", "8")]),
                         [dict(kind="gap", lower="3", upper="3")])
        self.assertEqual(ip.diagnose("0", "8", [part("0", "4"), part("3", "8")]),
                         [dict(kind="overlap", lower="3", upper="4")])
        self.assertEqual(ip.diagnose("0", "8", [part("-1", "8")]),
                         [dict(kind="outside", lower="-1", upper="8"), dict(kind="gap", lower="0", upper="8")])
        self.assertEqual(ip.diagnose("0", "8", [part("5", "4"), part("0", "8")]),
                         [dict(kind="empty", lower="5", upper="4")])
        self.assertEqual(ip.diagnose("0", "2", []), [dict(kind="gap", lower="0", upper="2")])

    def test_skeleton_counts_and_transactions(self):
        self.assertEqual(h.skeleton_count("simultaneous_k", 3, 4, 6), 15)
        self.assertEqual(h.skeleton_count("simultaneous_k", 0, 4, 6), 0)
        self.assertEqual(h.transaction_identities(3), ["000", "001", "010", "011", "012"])
        self.assertEqual(h.transaction_identity_count(4), 15)

    def test_identity_pages_seek_to_large_ordinal(self):
        self.assertEqual(h.transaction_identities(4, start=4, size=3),
                         h.transaction_identities(4, size=15)[4:7])
        total = h.transaction_identity_count(20)
        self.assertEqual(h.transaction_identities(20, start=total - 1, size=2),
                         [','.join(map(str, range(20)))])
        self.assertEqual(h.transaction_identities(20, start=total), [])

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
        for result in ("error", "canceled", "sat", "unsupported", "anything-else"):
            self.assertEqual(ep.classify(solver_result=result), "unknown")
            self.assertEqual(ep.classify(solver_result=result, expanded=True), "unknown")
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

    def test_prefix_pruning_requires_consistent_solver_scope(self):
        task = dict(snapshotId="S", profileId="P", modelDigest="M", adapterVersion="V")
        constraints = [dict(op="var", name="a"), dict(op="var", name="b")]
        calls = []

        def solve(request):
            calls.append(request)
            return dict(status="unsat", assumptionStatus="consistent", inputDigest="digest", solverVersion="v1")

        result = ep.evaluate_prefix(task, constraints, source="spec", execute=solve)
        self.assertTrue(result["candidate"]["skipDescendants"])
        self.assertFalse(result["candidate"]["autoApproved"])
        self.assertEqual(calls[0]["terms"]["condition"], dict(op="and", args=constraints))
        self.assertFalse(ep.evaluate_prefix(task, constraints, source="rtl", execute=solve)["candidate"]["skipDescendants"])
        result = ep.evaluate_prefix(task, constraints, source="spec", execute=lambda _: dict(
            status="unsat", assumptionStatus="inconsistent", inputDigest="digest", solverVersion="v1"))
        self.assertEqual(result["state"], "unknown")
        self.assertFalse(result["candidate"]["skipDescendants"])
        incomplete = ep.evaluate_prefix(dict(task, profileId=None), constraints, source="spec", execute=solve)
        self.assertFalse(incomplete['candidate']['skipDescendants'])

    def test_partitions_register_and_map_to_obligations(self):
        import coverage_report
        import decision_table
        rows = decision_table.partition_candidate_rows("T1", "p1", fifo())
        self.assertEqual(len(rows), 5)
        self.assertEqual(len({r["id"] for r in rows}), 5)
        self.assertTrue(all(not r["verified"] and r["specificationState"] == "unknown" for r in rows))
        r = coverage_report.map_split_to_obligations(rows, {rows[0]["id"]: ["OB1"], rows[1]["id"]: ["NOPE"]}, {"OB1"})
        self.assertEqual(r["counts"], dict(total=5, mapped=1, unmapped=4, evaluated=0, passed=0))
        self.assertEqual(r["rows"][1]["obligationState"], "unknown_obligation")
        self.assertFalse(any(x["passed"] or x["evaluated"] for x in r["rows"]))

    def test_profile_and_version_differences(self):
        import decision_table
        base = dict(axis="occupancy", lower="0", upper="8", boundaries=["1"], comparisons=[])
        a = ip.propose(context=dict(profileId="p1"), **base)
        b = ip.propose(context=dict(profileId="p2"), **base)
        self.assertEqual(a, ip.propose(context=dict(profileId="p1"), **base))
        self.assertNotEqual(a["scopeDigest"], b["scopeDigest"])
        self.assertNotEqual([p["id"] for p in a["partitions"]], [p["id"] for p in b["partitions"]])
        ra = decision_table.partition_candidate_rows("T1", "p1", a)
        rb = decision_table.partition_candidate_rows("T1", "p2", a)
        self.assertTrue({r["id"] for r in ra}.isdisjoint(r["id"] for r in rb))
        for bad in (dict(a, version="integer-cuts-0"), {k: v for k, v in a.items() if k != "version"}, None):
            with self.assertRaises(ValueError):
                decision_table.partition_candidate_rows("T1", "p1", bad)

    def test_prune_requires_matching_proof_metadata(self):
        base = dict(state="proven_unsat", assumptions_approved=True, monotone=True, scope="S")
        self.assertFalse(ep.prune_candidate(query_digest="", solver_version="s1", **base)["skipDescendants"])
        self.assertFalse(ep.prune_candidate(query_digest="d", solver_version="", **base)["skipDescendants"])
        with self.assertRaises(ValueError):
            ep.prune_candidate(query_digest="d", solver_version="s1", **dict(base, state="bogus"))


if __name__ == "__main__":
    unittest.main()
