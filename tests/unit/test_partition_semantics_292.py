import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sael.analysis import exploration_plan as plan, exploration_pruning as prune
from sael.analysis import high_order_exploration as high
from sael.analysis import bounded_solver
from sael.analysis.partition_reference_probe import check_vectors
from sael.combination import integer_partitions as integers


def fixture(name):
    return json.loads((ROOT / "tests/contracts" / name).read_text(encoding="utf8"))


class PartitionSemantics292(unittest.TestCase):
    def test_vectors(self):
        self.assertEqual(check_vectors(fixture("partition-exploration-vectors.json")), [])

    def test_pe_01_gap(self):
        self.assertEqual(integers.diagnose("0", "3", [dict(lower="0", upper="2")]),
                         [dict(kind="gap", lower="3", upper="3")])

    def test_pe_02_overlap(self):
        self.assertEqual(integers.diagnose("0", "3", [dict(lower="0", upper="2"),
                         dict(lower="2", upper="3")])[0]["kind"], "overlap")

    def test_pe_03_empty_domain(self):
        with self.assertRaises(ValueError):
            integers.propose(axis="x", lower="2", upper="1", comparisons=[], boundaries=[], context={})

    def test_pe_04_inconsistent_assumptions(self):
        result = bounded_solver.solve(dict(id="T", kind="gap", variables={"x": dict(type="Int", min=0, max=7)},
            queries=["x < 4", "x >= 4"], assumptions=[dict(id="A", expr="x > 9", reviewState="approved")]))
        self.assertEqual(result["assumptionStatus"], "inconsistent")
        self.assertFalse(result["downstreamCoverageAllowed"])

    def test_pe_05_arithmetic_unknown(self):
        result = integers.propose_contract(axis="x", lower="0", upper="8", boundaries=[], context={},
                                          comparisons=[dict(operator="+", constant="2")])
        self.assertEqual(result["status"], "unknown")

    def test_pe_06_xz_unknown(self):
        result = integers.propose_contract(axis="x", lower="0", upper="8", boundaries=[], context={},
                                          comparisons=[dict(operator="==", constant="x")])
        self.assertEqual(result["status"], "unknown")

    def test_pe_07_forbidden_stimulus_obligation(self):
        result = prune.prune_candidate(state="proven_unsat", assumptions_approved=True, monotone=True,
                                     query_digest="q", solver_version="v", scope="S")
        self.assertFalse(result["removesForbiddenStimulusCheck"])
        self.assertFalse(result["autoApproved"])

    def test_pe_08_partition_replacement(self):
        args = dict(axis="x", lower="0", upper="8", comparisons=[], context={"profileId": "P"})
        old = integers.propose(boundaries=[], **args)
        new = integers.propose(boundaries=["4"], **args)
        self.assertNotEqual(old["scopeDigest"], new["scopeDigest"])
        self.assertTrue({p["id"] for p in old["partitions"]}.isdisjoint(p["id"] for p in new["partitions"]))

    def test_pe_09_occurrences(self):
        self.assertIn(("a", "a"), [high.skeleton_at("ordered_k", ["a"], 4, 0, 4)[:2]])
        self.assertIn("001", high.transaction_identities(3))
        self.assertIn("000", high.transaction_identities(3))

    def test_pe_10_direction(self):
        a = plan.skeleton_at("ordered_pair", ["a", "b"], 1)
        b = plan.skeleton_at("ordered_pair", ["a", "b"], 2)
        self.assertEqual((a, b), (("a", "b"), ("b", "a")))

    def test_pe_11_resource_identity(self):
        result = high.resource_case_at({"labelA": ["resource1"], "labelB": ["resource1"]}, 0)
        self.assertEqual(result["relations"][0]["kind"], "same")

    def test_pe_12_cross_domain(self):
        self.assertEqual(high.classify_time(["a", "b"])["status"], "unknown")

    def test_pe_13_priority(self):
        ordered = prune.order_branches([dict(key="x", category="other"),
                 dict(key="y", category="explicit_requirement"), dict(key="z", category="reset_error_intervention")])
        self.assertEqual([x["key"] for x in ordered], ["y", "z", "x"])

    def test_pe_14_pairwise_scope(self):
        scope = plan.scope_statement(3)
        self.assertIn("ordered_triple", str(scope["notEnumerated"]))
        self.assertIn("arity", str(scope["notEnumerated"]))

    def test_pe_15_monotone_proof(self):
        p = prune.prune_candidate(state="proven_unsat", assumptions_approved=True, monotone=True,
                                  query_digest="q", solver_version="v", scope="S", descendants=12)
        self.assertTrue(p["skipDescendants"])
        self.assertEqual(p["proof"]["descendants"], "12")

    def test_pe_16_rtl_cannot_exclude(self):
        p = prune.prune_candidate(state="proven_unsat", assumptions_approved=True, monotone=True,
                                  query_digest="q", solver_version="v", scope="S", source="rtl")
        self.assertFalse(p["skipDescendants"])

    def test_pe_17_timeout(self):
        self.assertEqual(prune.classify(solver_result="timeout"), "unknown")

    def test_pe_18_budget(self):
        self.assertEqual(prune.classify(budget_exhausted=True), "deferred")
        self.assertEqual(plan.progress(10, 3)["rate"], 0.3)

    def test_pe_19_cursor_rollback(self):
        cursor = plan.new_cursor("P", 1)
        def fail(_):
            raise ValueError("producer failed")
        with self.assertRaises(ValueError):
            plan.page(dict(id="P", revision=1), cursor, 3, fail)
        self.assertEqual(cursor["nextOrdinal"], "0")

    def test_pe_20_revision_rejected(self):
        with self.assertRaises(ValueError):
            plan.page(dict(id="P", revision=2), plan.new_cursor("P", 1), 1, lambda i: i)

    def test_pe_21_unknown_denominator(self):
        self.assertIsNone(plan.progress(None, 5)["rate"])

    def test_pe_22_fifo_full(self):
        rows = fixture("fifo-decision-oracle.json")["rows"]
        row = next(r for r in rows if r["input"] == dict(rst_n=1, pre_occupancy=8, wr_en=1, rd_en=1))
        self.assertEqual((row["expected"]["wr_accept"], row["expected"]["rd_accept"]), (0, 1))

    def test_pe_23_fifo_empty(self):
        rows = fixture("fifo-decision-oracle.json")["rows"]
        row = next(r for r in rows if r["input"] == dict(rst_n=1, pre_occupancy=0, wr_en=1, rd_en=1))
        self.assertEqual((row["expected"]["wr_accept"], row["expected"]["rd_accept"]), (1, 0))

    def test_pe_24_fifo_reset(self):
        rows = fixture("fifo-decision-oracle.json")["rows"]
        for row in (r for r in rows if r["input"]["rst_n"] == 0):
            self.assertEqual(row["expected"]["post_occupancy"], 0)
            self.assertNotIn("memory_clear", row["expected"])
            self.assertIn("REQ-FIFO-005", row["requirementRefs"])

    def test_pe_25_fifo_pointer_wrap(self):
        events = fixture("fifo-oracle-sequences.json")["cases"][1]["events"]
        self.assertTrue(any(a["expectedPost"]["wr_ptr"] == 7 and b["expectedPost"]["wr_ptr"] == 0
                            and b["inputs"]["rst_n"] for a, b in zip(events, events[1:])))

    def test_pe_26_fifo_order_separate(self):
        for case in fixture("fifo-oracle-sequences.json")["cases"]:
            queue = []
            for event in case["events"]:
                inputs, sample, post = event["inputs"], event["expectedSample"], event["expectedPost"]
                if not inputs["rst_n"]:
                    queue.clear()
                else:
                    if sample["rd_accept"]:
                        self.assertTrue(queue)
                        self.assertEqual(post["rd_data"], queue.pop(0))
                    if sample["wr_accept"]:
                        queue.append(inputs["wr_data"])

    def test_contract_ids_are_covered(self):
        cases = fixture("partition-exploration-cases.json")["cases"]
        names = [name for name in dir(self) if name.startswith("test_pe_")]
        self.assertEqual({c["id"] for c in cases}, {"PE-" + n[8:10] for n in names})


if __name__ == "__main__":
    unittest.main()
