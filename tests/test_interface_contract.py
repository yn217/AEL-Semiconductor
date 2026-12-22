import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from interface_contract import analyze, comb_loop_candidates, evaluate_binding


def ep(id, direction, width=8, **kw):
    d = {"id": id, "instanceRef": "u_" + id, "direction": direction, "width": width,
         "domainRefs": ["clk_a"], "snapshot": "s1", "profile": "p1"}
    d.update(kw)
    return d


def bind(**kw):
    d = {"id": "b1", "producerRef": "p", "consumerRef": "c",
         "bitMappings": [{"from": [0, 7], "to": [0, 7]}]}
    d.update(kw)
    return d


def clause(kind, ref, pred="rv"):
    return {"kind": kind, "endpointRef": ref, "predicateRef": pred, "snapshot": "s1", "profile": "p1"}


def check(result, name):
    return next(f for f in result["findings"] if f["check"] == name)


class BindingTest(unittest.TestCase):
    def ev(self, p=None, c=None, b=None, clauses=(), adapters=()):
        return evaluate_binding(b or bind(), [p or ep("p", "out"), c or ep("c", "in")], clauses, adapters)

    def test_clean_binding_still_unknown_without_clauses(self):
        r = self.ev()
        self.assertEqual(check(r, "direction")["status"], "ok")
        self.assertEqual(check(r, "width")["status"], "ok")
        self.assertEqual(check(r, "contract")["reason"], "clause_missing")
        self.assertEqual(r["status"], "unknown")

    def test_both_clauses_defer_to_solver_not_ok(self):
        r = self.ev(clauses=[clause("guarantee", "p"), clause("assumption", "c")])
        self.assertEqual(check(r, "contract")["reason"], "pending_counterexample_search_doc91")
        self.assertEqual(r["status"], "unknown")

    def test_one_sided_clause_unknown(self):
        r = self.ev(clauses=[clause("guarantee", "p")])
        self.assertEqual(check(r, "contract")["missing"], ["consumerAssumption"])

    def test_direction_reversed_and_undefined(self):
        self.assertEqual(check(self.ev(p=ep("p", "in")), "direction")["status"], "mismatch")
        self.assertEqual(check(self.ev(p=ep("p", None)), "direction")["status"], "unknown")

    def test_width_conversion_requires_contract(self):
        c = ep("c", "in", 16)
        b = bind(bitMappings=[{"from": [0, 7], "to": [0, 15]}])
        self.assertEqual(check(self.ev(c=c, b=b), "width")["reason"], "width_conversion_contract_missing")
        b2 = bind(adapterRef="pack")
        self.assertEqual(check(self.ev(c=c, b=b2, adapters=["pack"]), "width")["status"], "ok")
        self.assertEqual(check(self.ev(c=c, b=b2), "width")["reason"], "adapter_not_found")

    def test_unknown_width_not_zero(self):
        self.assertEqual(check(self.ev(c=ep("c", "in", None)), "width")["status"], "unknown")

    def test_slice_width_used(self):
        c = ep("c", "in", 32, slice={"lsb": 0, "msb": 7})
        self.assertEqual(check(self.ev(c=c), "width")["status"], "ok")

    def test_bit_mapping_gap_overlap_range_missing(self):
        gap = bind(bitMappings=[{"from": [0, 3], "to": [0, 3]}])
        self.assertEqual(check(self.ev(b=gap), "bitMapping")["reason"], "consumer_slice_gap")
        ov = bind(bitMappings=[{"from": [0, 7], "to": [0, 7]}, {"from": [0, 0], "to": [0, 0]}])
        self.assertEqual(check(self.ev(b=ov), "bitMapping")["reason"], "slice_overlap")
        oob = bind(bitMappings=[{"from": [0, 8], "to": [0, 8]}])
        self.assertEqual(check(self.ev(b=oob), "bitMapping")["reason"], "mapping_out_of_range")
        self.assertEqual(check(self.ev(b=bind(bitMappings=[])), "bitMapping")["status"], "unknown")

    def test_domain(self):
        self.assertEqual(check(self.ev(c=ep("c", "in", domainRefs=["clk_b"])), "domain")["status"], "mismatch")
        self.assertEqual(check(self.ev(c=ep("c", "in", domainRefs=[])), "domain")["status"], "unknown")

    def test_profile_difference_and_missing(self):
        self.assertEqual(check(self.ev(c=ep("c", "in", profile="p2")), "profile")["reason"],
                         "profile_or_snapshot_differs")
        self.assertEqual(check(self.ev(c=ep("c", "in", profile=None)), "profile")["reason"],
                         "profile_or_snapshot_missing")

    def test_unresolved_endpoint_and_same_name_instances(self):
        r = evaluate_binding(bind(producerRef="zz"), [ep("c", "in")])
        self.assertEqual(r["findings"][0]["reason"], "endpoint_unresolved")
        r = evaluate_binding(bind(producerRef="zz", unconnectedReason="spare"), [ep("c", "in")])
        self.assertEqual(r["findings"][0]["reason"], "unconnected_declared")
        p1, p2 = ep("p", "out", portRef="data"), ep("p2", "out", portRef="data")
        self.assertNotEqual(p1["instanceRef"], p2["instanceRef"])
        r = evaluate_binding(bind(producerRef="p2"), [p1, p2, ep("c", "in")])
        self.assertEqual(check(r, "direction")["status"], "ok")


class ResetDependencyTest(BindingTest):
    def test_reset_match_mismatch_unknown(self):
        def e(n, d, **kw):
            return ep(n, d, **{"resetRefs": ["rst_a"], "resetActiveLow": True, **kw})
        self.assertEqual(check(self.ev(p=e("p", "out"), c=e("c", "in")), "reset")["status"], "ok")
        r = self.ev(p=e("p", "out"), c=e("c", "in", resetRefs=["rst_b"]))
        self.assertEqual(check(r, "reset")["reason"], "reset_differs")
        r = self.ev(p=e("p", "out"), c=e("c", "in", resetActiveLow=False))
        self.assertEqual(check(r, "reset")["reason"], "reset_polarity_differs")
        self.assertEqual(check(self.ev(), "reset")["status"], "unknown")
        r = self.ev(p=ep("p", "out", resetRefs=["r"]), c=ep("c", "in", resetRefs=["r"]))
        self.assertEqual(check(r, "reset")["reason"], "reset_polarity_unknown")

    def test_unresolved_dependency_not_ok(self):
        r = self.ev(c=ep("c", "in", dependencyRefs=["ip_rel_9"]))
        self.assertEqual(check(r, "dependency")["status"], "unknown")
        r = self.ev(c=ep("c", "in", dependencyRefs=["ip_rel_9"], resolvedRefs=["ip_rel_9"]))
        self.assertEqual(check(r, "dependency")["status"], "ok")

    def test_two_ip_synthetic_ok_and_ng_pairs(self):
        good = {"resetRefs": ["rst_n"], "resetActiveLow": True}
        r = self.ev(p=ep("p", "out", **good), c=ep("c", "in", **good))
        self.assertEqual([check(r, n)["status"] for n in ("direction", "width", "domain", "reset")], ["ok"] * 4)
        bad = self.ev(p=ep("p", "out", **good), c=ep("c", "in", 16, domainRefs=["clk_b"], resetRefs=["x"], resetActiveLow=True))
        self.assertEqual([check(bad, n)["status"] for n in ("width", "domain", "reset")], ["mismatch"] * 3)
        self.assertNotEqual(bad["status"], "ok")


class LoopTest(unittest.TestCase):
    def test_loop_is_candidate_only(self):
        r = comb_loop_candidates([("a", "b"), ("b", "c"), ("c", "a"), ("c", "d"), ("e", "e")])
        self.assertEqual([x["nodes"] for x in r], [["a", "b", "c"], ["e"]])
        self.assertTrue(all(x["deadlock"] == "unknown" for x in r))
        self.assertEqual(comb_loop_candidates([("a", "b")]), [])

    def test_analyze(self):
        m = {"endpoints": [ep("p", "out"), ep("c", "in")], "bindings": [bind()], "combEdges": [("x", "x")]}
        r = analyze(m)
        self.assertEqual(len(r["results"]), 1)
        self.assertEqual(len(r["combLoopCandidates"]), 1)


if __name__ == "__main__":
    unittest.main()
