import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from interface_contract import analyze, comb_loop_candidates, connections, evaluate_binding


def ep(id, direction, width=8, **kw):
    d = {"id": id, "instanceRef": "u_" + id, "direction": direction, "width": width,
         "domainRefs": ["clk_a"], "snapshot": "s1", "profile": "p1"}
    d.update(kw)
    return d


def bind(**kw):
    d = {"id": "b1", "producerRef": "p", "consumerRef": "c",
         "snapshot": "s1", "profile": "p1",
         "bitMappings": [{"from": [0, 7], "to": [0, 7]}]}
    d.update(kw)
    return d


def clause(kind, ref, pred="rv"):
    return {"kind": kind, "endpointRef": ref, "predicateRef": pred, "snapshot": "s1", "profile": "p1"}


def check(result, name):
    return next(f for f in result["findings"] if f["check"] == name)


class BindingTest(unittest.TestCase):
    def test_binding_scope_must_match_endpoints(self):
        result = self.ev(b=bind(snapshot="old"))
        self.assertEqual(check(result, "profile")["reason"], "profile_or_snapshot_differs")
        missing = bind()
        del missing["snapshot"]
        self.assertEqual(check(self.ev(b=missing), "profile")["reason"], "profile_or_snapshot_missing")

    def test_approved_same_event_contracts_use_bounded_inclusion(self):
        from interface_contract import compatibility
        common = dict(domain='clk', snapshot='s', profile='p', event='sample', reviewState='approved')
        g, a = dict(common, predicateRef='g'), dict(common, predicateRef='a')
        ctx = dict(snapshot='s', profile='p', event='sample', variables={'x': dict(type='Int', min=0, max=7)},
                   expressions={'g': 'x < 3', 'a': 'x < 5'})
        self.assertEqual(compatibility(g, a, ctx)['verdict'], 'compatible')
        bad = compatibility(a, g, ctx)
        self.assertEqual((bad['verdict'], bad['solver']['witness']), ('incompatible', {'x': 3}))
        self.assertEqual(compatibility(g, dict(a, event='other'), ctx)['verdict'], 'unknown')
        self.assertEqual(compatibility(g, a, dict(ctx, domain=['x > 9']))['verdict'], 'unknown')

    def test_malformed_width_and_mapping_are_unknown(self):
        self.assertEqual(check(self.ev(c=ep('c', 'in', True)), 'width')['status'], 'unknown')
        self.assertEqual(check(self.ev(c=ep('c', 'in', slice='bad')), 'width')['status'], 'unknown')
        r = self.ev(b=bind(bitMappings=[{'from': [0], 'to': [0, 7]}]))
        self.assertEqual(check(r, 'bitMapping')['reason'], 'mapping_range_unknown')

    def test_candidate_contract_direction_and_slice_shapes(self):
        r = self.ev(p=ep('p', 'output'), c=ep('c', 'input'),
                    b=bind(bitMappings=[dict(producerSlice=dict(lsb=0, msb=7),
                                             consumerSlice=dict(lsb=0, msb=7))]))
        self.assertEqual(check(r, 'direction')['status'], 'ok')
        self.assertEqual(check(r, 'bitMapping')['status'], 'ok')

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
        self.assertEqual(check(self.ev(c=c, b=b2, adapters=["pack"]), "width")["status"], "unknown")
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

    def test_tie_off_requires_all_fields(self):
        full = dict(width=1, value="1'b0", mode="static", reservedBit=0, activePolarity="low", approvalRef="A-1")
        r = evaluate_binding(bind(producerRef="zz", unconnectedReason="reserved", tieOff=full), [ep("c", "in")])
        self.assertEqual(check(r, "tieOff")["status"], "ok")
        r = evaluate_binding(bind(producerRef="zz", unconnectedReason="reserved", tieOff=dict(value="1'b0")),
                             [ep("c", "in")])
        self.assertEqual((check(r, "tieOff")["status"], check(r, "tieOff")["missing"]),
                         ("unknown", ["width", "mode", "reservedBit", "activePolarity", "approvalRef"]))


class AdapterAndSelectionTest(unittest.TestCase):
    ev = BindingTest.ev
    wide = ep("c", "in", 16)
    b = bind(adapterRef="pack", bitMappings=[{"from": [0, 7], "to": [0, 15]}])

    def test_adapter_contents_required_when_given_as_dict(self):
        full = {"pack": {"packing": "lo_first", "byteEnable": "declared", "ordering": "in_order",
                         "lifecycle": "approved", "snapshot": "s1", "profile": "p1",
                         "sourceAnchorRefs": ["adapter.md#L1"]}}
        self.assertEqual(check(self.ev(c=self.wide, b=self.b, adapters=full), "width")["status"], "ok")
        part = {"pack": {"packing": "lo_first"}}
        f = check(self.ev(c=self.wide, b=self.b, adapters=part), "width")
        self.assertEqual((f["status"], f["reason"]), ("mismatch", "width_adapter_contract_incomplete"))
        self.assertEqual(f["missing"], ["byteEnable", "ordering"])

    def test_89_selection_kinds(self):
        for sel in ("dynamic", "unpacked_index", "bogus"):
            c = ep("c", "in", 8, selection=sel)
            self.assertEqual(check(self.ev(c=c), "width")["status"], "unknown", sel)
        self.assertEqual(check(self.ev(c=ep("c", "in", 8, selection="packed_slice")), "width")["status"], "unknown")
        c = ep("c", "in", 32, selection="packed_slice", slice={"lsb": 0, "msb": 7})
        self.assertEqual(check(self.ev(c=c), "width")["status"], "ok")
        self.assertEqual(check(self.ev(c=ep("c", "in", 8, selection="whole")), "width")["status"], "ok")

    def test_out_of_range_slices_and_unknown_reset_cannot_match(self):
        p = ep('p', 'out', 8, selection='packed_slice', slice={'lsb': 8, 'msb': 15},
               resetPolarity='unknown', resetKind='unknown')
        c = ep('c', 'in', 8, selection='packed_slice', slice={'lsb': 8, 'msb': 15},
               resetPolarity='unknown', resetKind='unknown')
        result = self.ev(p=p, c=c)
        self.assertEqual(check(result, 'width')['status'], 'unknown')
        self.assertEqual(check(result, 'reset')['status'], 'unknown')
        p['domainRefs'] = c['domainRefs'] = ['unknown']
        self.assertEqual(check(self.ev(p=p, c=c), 'domain')['status'], 'unknown')

    def test_compatibility_never_confirmed_without_basis(self):
        from interface_contract import compatibility
        g = {"predicate": "a", "domain": "clk_a"}
        self.assertEqual(compatibility(g, {"predicate": "b", "domain": "clk_a"})["verdict"], "unknown")
        self.assertEqual(compatibility(g, {"predicate": "a", "domain": "clk_b"})["verdict"], "incompatible")
        self.assertEqual(compatibility({"predicate": "a"}, g)["basis"], "domain_unknown")

    def test_added_rules_stay_unknown_when_evidence_missing(self):
        # reset/dependency checks are not docs/39 §7.2 rules; absent data must not yield ok
        r = self.ev()
        self.assertEqual(check(r, "reset")["status"], "unknown")
        self.assertNotEqual(r["status"], "ok")

    def test_connections_output_never_confirmed(self):
        items = connections(page([edge("a", "x", [("p", "n")]), edge("b", "y", [("q", "n")])]))["items"]
        for item in items:
            self.assertIn(item["compatibility"], ("unknown",))
            self.assertNotIn(item["direction"], ("ok", "compatible", "in", "out"))


class ResetAndSourceTest(unittest.TestCase):
    ev = BindingTest.ev
    def test_reset_polarity_differs_returns_both_sources(self):
        p = ep("p", "out", resetPolarity="active_low", resetKind="async", sourceText="rst_n async")
        c = ep("c", "in", resetPolarity="active_high", resetKind="async",
               sourceAnchors=["spec.md#L3"], sourceText="rst sync")
        r = self.ev(p=p, c=c)
        f = check(r, "reset")
        self.assertEqual((f["status"], f["reason"], f["fields"]), ("mismatch", "reset_assumption_differs", ["resetPolarity"]))
        self.assertEqual(r["status"], "mismatch")
        self.assertEqual(r["sources"]["producer"]["sourceText"], "rst_n async")
        self.assertEqual(r["sources"]["consumer"]["sourceAnchors"], ["spec.md#L3"])

    def test_reset_unknown_peer_is_not_mismatch(self):
        r = self.ev(p=ep("p", "out", resetPolarity="active_low", resetKind="sync"))
        self.assertEqual(check(r, "reset")["status"], "unknown")

    def test_reset_equal_ok_and_absent_skipped(self):
        kw = dict(resetPolarity="active_low", resetKind="sync")
        self.assertEqual(check(self.ev(p=ep("p", "out", **kw), c=ep("c", "in", **kw)), "reset")["status"], "ok")
        self.assertEqual(check(self.ev(), "reset")["status"], "unknown")

    def test_width_mismatch_regression_with_sources(self):
        c = ep("c", "in", 16, sourceText="16bit")
        r = self.ev(c=c, b=bind(bitMappings=[{"from": [0, 7], "to": [0, 15]}]))
        self.assertEqual(check(r, "width")["status"], "mismatch")
        self.assertEqual(r["sources"]["consumer"]["sourceText"], "16bit")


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
        r = self.ev(p=ep("p", "out", dependencyRefs=[]),
                    c=ep("c", "in", dependencyRefs=["ip_rel_9"], resolvedRefs=["ip_rel_9"]))
        self.assertEqual(check(r, "dependency")["status"], "ok")

    def test_dependency_inventory_is_endpoint_scoped(self):
        self.assertEqual(check(self.ev(), "dependency")["status"], "unknown")
        p = ep("p", "out", dependencyRefs=["IP-A"], resolvedRefs=[])
        c = ep("c", "in", dependencyRefs=[], resolvedRefs=["IP-A"])
        self.assertEqual(check(self.ev(p=p, c=c), "dependency")["status"], "unknown")
        p["resolvedRefs"] = ["IP-A"]
        self.assertEqual(check(self.ev(p=p, c=c), "dependency")["status"], "ok")

    def test_one_sided_reset_reference_is_unknown(self):
        common = dict(resetPolarity="active_low", resetKind="sync")
        p = ep("p", "out", resetRefs=["rst_a"], **common)
        c = ep("c", "in", **common)
        self.assertEqual(check(self.ev(p=p, c=c), "reset")["status"], "unknown")

    def test_two_ip_synthetic_ok_and_ng_pairs(self):
        good = {"resetRefs": ["rst_n"], "resetActiveLow": True}
        r = self.ev(p=ep("p", "out", **good), c=ep("c", "in", **good))
        self.assertEqual([check(r, n)["status"] for n in ("direction", "width", "domain", "reset")], ["ok"] * 4)
        bad = self.ev(p=ep("p", "out", **good), c=ep("c", "in", 16, domainRefs=["clk_b"], resetRefs=["x"], resetActiveLow=True))
        self.assertEqual([check(bad, n)["status"] for n in ("width", "domain", "reset")], ["mismatch"] * 3)
        self.assertNotEqual(bad["status"], "ok")


class Issue311Test(unittest.TestCase):
    ev = BindingTest.ev

    def seg(self, **kw):
        base = dict(sourceEndpointId="p", targetEndpointId="c", sourceLsbOffset=0, targetLsbOffset=0,
                    length=8, order="forward")
        base.update(kw)
        return base

    def test_descending_slice_width(self):
        c = ep("c", "in", None, slice={"msb": 0, "lsb": 7})
        self.assertEqual(check(self.ev(c=c), "width")["status"], "ok")

    def test_89_segment_forward_and_reverse(self):
        self.assertEqual(check(self.ev(b=bind(bitMappings=[self.seg()])), "bitMapping")["status"], "ok")
        f = check(self.ev(b=bind(bitMappings=[self.seg(order="reverse")])), "bitMapping")
        self.assertEqual((f["status"], f["orders"]), ("ok", ["reverse"]))

    def test_89_segment_invalid_inputs_are_unknown_findings(self):
        base = self.seg()
        without_order = {k: v for k, v in base.items() if k != "order"}
        cases = [
            ("mapping_order_unknown", self.seg(order="sideways")),
            ("mapping_order_unknown", without_order),
            ("mapping_range_unknown", self.seg(length=0)),
            ("mapping_range_unknown", self.seg(length="8")),
            ("mapping_range_unknown", self.seg(sourceLsbOffset=-1)),
            ("mapping_endpoint_mismatch", self.seg(sourceEndpointId="zz")),
            ("mapping_range_unknown", "not-a-mapping"),
        ]
        for reason, segment in cases:
            with self.subTest(reason=reason, segment=segment):
                f = check(self.ev(b=bind(bitMappings=[segment])), "bitMapping")
                self.assertEqual((f["status"], f["reason"]), ("unknown", reason))

    def test_89_segment_beyond_declared_width_is_mismatch(self):
        f = check(self.ev(p=ep("p", "out", 4), b=bind(bitMappings=[self.seg(order="reverse")])), "bitMapping")
        self.assertEqual((f["status"], f["reason"]), ("mismatch", "mapping_out_of_range"))

    def test_inout_on_both_ends_is_unknown(self):
        f = check(self.ev(p=ep("p", "inout"), c=ep("c", "inout")), "direction")
        self.assertEqual((f["status"], f["reason"]), ("unknown", "direction_bidirectional_unspecified"))

    def test_inout_on_one_end_is_unknown(self):
        f = check(self.ev(p=ep("p", "inout"), c=ep("c", "in")), "direction")
        self.assertEqual((f["status"], f["reason"]), ("unknown", "direction_bidirectional_unspecified"))

    def test_adapter_id_list_is_not_a_contract(self):
        c = ep("c", "in", 16)
        b = bind(adapterRef="pack", bitMappings=[{"from": [0, 7], "to": [0, 15]}])
        f = check(self.ev(c=c, b=b, adapters=["pack"]), "width")
        self.assertEqual((f["status"], f["reason"]), ("unknown", "width_adapter_contract_unavailable"))

    def test_adapter_list_of_contract_records(self):
        c = ep("c", "in", 16)
        b = bind(adapterRef="pack", bitMappings=[{"from": [0, 7], "to": [0, 15]}])
        spec = {"id": "pack", "packing": "lo_first", "byteEnable": "declared", "ordering": "in_order",
                "lifecycle": "approved", "snapshot": "s1", "profile": "p1",
                "sourceAnchorRefs": ["adapter.md#L1"]}
        self.assertEqual(check(self.ev(c=c, b=b, adapters=[spec]), "width")["status"], "ok")
        partial = {k: v for k, v in spec.items() if k != "ordering"}
        f = check(self.ev(c=c, b=b, adapters=[partial]), "width")
        self.assertEqual((f["status"], f["missing"]), ("mismatch", ["ordering"]))

    def test_contract_scope_must_match_endpoints_and_clauses(self):
        g, a = clause("guarantee", "p"), clause("assumption", "c")
        for pair in ([g, dict(a, snapshot="s2")], [dict(g, profile="p2"), a]):
            with self.subTest(pair=pair):
                f = check(self.ev(clauses=pair), "contract")
                self.assertEqual((f["status"], f["reason"]), ("unknown", "clause_scope_differs"))
        self.assertEqual(check(self.ev(clauses=[g, a]), "contract")["reason"], "pending_counterexample_search_doc91")

    def test_counterexample_search_wired_through_analyze(self):
        ctx = dict(snapshot="s", profile="p", event="sample", variables={"x": dict(type="Int", min=0, max=7)},
                   expressions={"g": "x < 3", "a": "x < 5"})
        common = dict(domain="clk", snapshot="s", profile="p", event="sample", reviewState="approved")

        def run(guarantee_pred, assumption_pred):
            eps = [ep("p", "out", snapshot="s", profile="p"), ep("c", "in", snapshot="s", profile="p")]
            clauses = [dict(common, kind="guarantee", endpointRef="p", predicateRef=guarantee_pred),
                       dict(common, kind="assumption", endpointRef="c", predicateRef=assumption_pred)]
            model = {"endpoints": eps, "bindings": [bind(snapshot="s", profile="p")], "clauses": clauses, "solverContext": ctx}
            return analyze(model)["results"][0]

        self.assertEqual(check(run("g", "a"), "contract")["status"], "ok")
        bad = check(run("a", "g"), "contract")
        self.assertEqual((bad["status"], bad["checks"][0]["solver"]["witness"]), ("mismatch", {"x": 3}))


class Audit311Test(unittest.TestCase):
    ev = BindingTest.ev

    def test_89_packed_slice_low_high_gives_width(self):
        p = ep("p", "out", 8, selection="packed_slice", low=0, high=7)
        self.assertEqual(check(self.ev(p=p), "width")["status"], "ok")

    def test_descending_slice_gives_width(self):
        c = ep("c", "in", 32, selection="packed_slice", slice={"msb": 0, "lsb": 7})
        self.assertEqual(check(self.ev(c=c), "width")["status"], "ok")

    def test_89_reverse_segment_is_reported(self):
        seg = {"sourceEndpointId": "p", "targetEndpointId": "c", "sourceLsbOffset": 0,
               "targetLsbOffset": 0, "length": 8, "order": "reverse"}
        f = check(self.ev(b=bind(bitMappings=[seg])), "bitMapping")
        self.assertEqual((f["status"], f["orders"]), ("ok", ["reverse"]))

    def test_89_segment_without_order_is_unknown(self):
        seg = {"sourceLsbOffset": 0, "targetLsbOffset": 0, "length": 8}
        f = check(self.ev(b=bind(bitMappings=[seg])), "bitMapping")
        self.assertEqual((f["status"], f["reason"]), ("unknown", "mapping_order_unknown"))

    def test_malformed_mapping_returns_unknown_not_exception(self):
        bad = ["x", {"from": "bad", "to": [0, 7]},
               {"sourceLsbOffset": 0, "targetLsbOffset": 0, "length": 0, "order": "forward"}]
        for m in bad:
            f = check(self.ev(b=bind(bitMappings=[m])), "bitMapping")
            self.assertEqual(f["status"], "unknown", m)

    def test_adapter_requires_approval_and_matching_scope(self):
        c = ep("c", "in", 16)
        b = bind(adapterRef="pack", bitMappings=[{"from": [0, 7], "to": [0, 15]}])
        spec = {"packing": "lo_first", "byteEnable": "declared", "ordering": "in_order",
                "snapshot": "s1", "profile": "p1", "sourceAnchorRefs": ["adapter.md#L1"]}
        f = check(self.ev(c=c, b=b, adapters={"pack": spec}), "width")
        self.assertEqual((f["status"], f["reason"]), ("unknown", "width_adapter_unapproved"))
        f = check(self.ev(c=c, b=b, adapters={"pack": dict(spec, lifecycle="approved", snapshot="s2")}), "width")
        self.assertEqual((f["status"], f["reason"]), ("unknown", "width_adapter_scope_unconfirmed"))
        f = check(self.ev(c=c, b=b, adapters={"pack": dict(spec, lifecycle="approved")}), "width")
        self.assertEqual(f["status"], "ok")


class EventAndApprovalTest(unittest.TestCase):
    def setUp(self):
        self.g = {"predicate": "a", "domain": "clk", "snapshot": "s", "profile": "p", "event": "e1",
                  "lifecycle": "approved"}
        self.a = dict(self.g, kind="assumption")

    def test_identical_predicate_requires_same_event(self):
        from interface_contract import compatibility
        self.assertEqual(compatibility(self.g, self.a)["verdict"], "compatible")
        self.assertEqual(compatibility(self.g, dict(self.a, event="e2"))["verdict"], "unknown")
        self.assertEqual(compatibility(self.g, dict(self.a, event=None))["basis"], "event_unknown_or_differs")
        self.assertEqual(compatibility(dict(self.g, event=None), dict(self.a, event=None))["verdict"], "unknown")

    def test_solver_path_requires_matching_event_and_approval(self):
        from interface_contract import compatibility
        ctx = dict(snapshot="s", profile="p", event="e1", variables={"x": dict(type="Int", min=0, max=7)},
                   expressions={"a": "x > 9"})
        g = dict(self.g, predicateRef="a")
        a = dict(self.a, predicateRef="a")
        self.assertEqual(compatibility(g, dict(a, event="e2"), ctx)["verdict"], "unknown")
        self.assertEqual(compatibility(dict(g, lifecycle="draft"), a, ctx)["basis"], "unapproved_clause")

    def test_candidate_clause_without_domain_stays_unknown(self):
        from interface_contract import compatibility
        g = dict(self.g, domain=None, predicateRef="a")
        a = dict(self.a, domain=None, predicateRef="a")
        ctx = dict(snapshot="s", profile="p", event="e1", variables={"x": dict(type="Int", min=0, max=7)},
                   expressions={"a": "x > 9"})
        self.assertEqual(compatibility(g, a, ctx)["basis"], "domain_unknown")

    def test_binding_contract_with_different_events_is_unknown(self):
        from interface_contract import evaluate_binding
        p = {"id": "P", "direction": "output", "width": 8, "domainRefs": ["clk"], "resetRefs": ["rst"],
             "resetActiveLow": False, "snapshot": "s", "profile": "p"}
        c = dict(p, id="C", direction="input")
        clauses = [dict(self.g, kind="guarantee", endpointRef="P", event="e1", predicateRef="a"),
                   dict(self.a, kind="assumption", endpointRef="C", event="e2", predicateRef="a")]
        res = evaluate_binding({"id": "B", "producerRef": "P", "consumerRef": "C", "bitMappings": [
            {"from": [7, 0], "to": [7, 0]}]}, [p, c], clauses)
        contract = next(f for f in res["findings"] if f["check"] == "contract")
        self.assertEqual(contract["status"], "unknown")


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




def edge(instance, module, ports, mode="named"):
    return {"instance": instance, "module": module, "connectionMode": mode,
            "connections": [{"name": n, "expression": e} for n, e in ports],
            "connectionCount": len(ports), "artifactId": "A", "resolution": "resolved"}


def page(items, **extra):
    return {"status": "available", "module": "top", "artifactId": "T", "items": items,
            "total": len(items), "start": 0, **extra}


class ConnectionsTest(unittest.TestCase):
    def test_catalog_groups_endpoints_across_pages(self):
        from sael.core.interface_contract import connection_catalog
        edges = [edge("a", "ip", [("o", "net")]), edge("b", "ip", [("i", "net")])]
        def fetch(start, size):
            return page(edges[start:start + 1], total=2, start=start)
        catalog = connection_catalog(fetch)
        self.assertTrue(catalog["complete"])
        self.assertEqual([e["instance"] for e in catalog["items"][0]["endpoints"]], ["a", "b"])
        self.assertFalse(connection_catalog(fetch, limit=1)["complete"])

    def test_same_module_instances_stay_distinct_and_order_kept(self):
        result = connections(page([edge("u1", "ip", [("o", "bus[7:0]")]),
                                   edge("u0", "ip", [("i", "bus[7:0]")])]))
        self.assertEqual(result["total"], 1)
        item = result["items"][0]
        self.assertEqual([e["instance"] for e in item["endpoints"]], ["u1", "u0"])
        self.assertEqual(item["slice"], [0, 7])
        self.assertTrue(result["complete"])

    def test_unknown_not_confirmed(self):
        item = connections(page([edge("a", "x", [("p", "n")]), edge("b", "y", [("q", "n")])]))["items"][0]
        self.assertEqual((item["direction"], item["compatibility"]), ("unknown", "unknown"))
        self.assertEqual((item["sides"]["spec"], item["sides"]["sva"]), ("unknown", "unknown"))

    def test_different_slices_not_joined(self):
        result = connections(page([edge("a", "x", [("p", "n[3:0]")]), edge("b", "y", [("q", "n[7:4]")])]))
        self.assertEqual(result["items"], [])

    def test_unsupported_and_truncated_are_incomplete(self):
        result = connections(page([edge("a", "x", [], mode="unsupported")]))
        self.assertFalse(result["complete"])
        self.assertEqual(result["skipped"][0]["instance"], "a")
        truncated = edge("c", "x", [("p", "n")])
        truncated["connectionCount"] = 150
        self.assertFalse(connections(page([truncated]))["complete"])

    def test_page_not_available_and_partial_page(self):
        self.assertEqual(connections({"status": "ambiguous", "items": []})["items"], [])
        self.assertFalse(connections(page([], total=5))["complete"])

    def test_overlapping_packed_slices_are_not_joined(self):
        result = connections(page([edge("a", "x", [("p", "d[7:0]")]), edge("b", "y", [("q", "d[7:0]")]),
                                   edge("c", "x", [("r", "d[3:0]")]), edge("e", "y", [("s", "d[3:0]")])]))
        self.assertEqual(result["items"], [])
        self.assertEqual({s["reason"] for s in result["skipped"]}, {"overlapping_slice"})
        self.assertFalse(result["complete"])

    def test_whole_net_with_slice_is_kept_as_before(self):
        result = connections(page([edge("a", "x", [("p", "d")]), edge("b", "y", [("q", "d")]),
                                   edge("c", "x", [("r", "d[3:0]")])]))
        self.assertEqual([i["id"] for i in result["items"]], ["top:d"])
        self.assertEqual(result["skipped"], [])

    def test_unparsed_expression_is_incomplete_but_other_nets_kept(self):
        result = connections(page([edge("a", "x", [("p", "n")]), edge("b", "y", [("q", "n")]),
                                   edge("c", "z", [("r", "f(m)")])]))
        self.assertEqual([i["net"] for i in result["items"]], ["n"])
        self.assertEqual(result["skipped"], [{"instance": "c", "port": "r", "reason": "expression_unparsed"}])
        self.assertFalse(result["complete"])

    def test_tie_off_and_unconnected_are_listed_not_joined(self):
        result = connections(page([edge("a", "x", [("p", "1'b0"), ("q", ""), ("r", None)])]))
        self.assertEqual(result["tieOffs"], [{"instance": "a", "port": "p", "value": "1'b0"}])
        self.assertEqual([u["port"] for u in result["unconnected"]], ["q", "r"])
        self.assertEqual(result["items"], [])
        self.assertTrue(result["complete"])


if __name__ == "__main__":
    unittest.main()
