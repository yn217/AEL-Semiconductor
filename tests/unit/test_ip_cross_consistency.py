"""Focused direct-boundary preview controls for EXT-106."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.core.ip_cross_consistency import compare_boundary


def fixture():
    scope = dict(snapshot="S", profile="P")
    common = dict(**scope, width=8, domainRefs=["clk"], resetPolarity="active_low",
                  resetKind="async", protocolVersion="1", signedness="unsigned",
                  byteOrder="little", protocolRef="rv", sourceAnchors=["spec#L1"])
    p = dict(common, id="p", instanceRef="top.a", direction="out", completion="valid&&ready",
             sourceText="producer spec text")
    c = dict(common, id="c", instanceRef="top.b", direction="in", accept="valid&&ready",
             sourceText="consumer spec text")
    b = dict(scope, id="b", producerRef="p", consumerRef="c",
             bitMappings=[dict(producerSlice=dict(msb=7, lsb=0), consumerSlice=dict(msb=7, lsb=0))])
    clause = dict(scope, domain="clk", event="edge", lifecycle="approved", sourceAnchors=["spec#L2"])
    g = dict(clause, id="g", endpointRef="p", kind="guarantee", predicateRef="G")
    a = dict(clause, id="a", endpointRef="c", kind="assumption", predicateRef="A")
    ctx = dict(**scope, event="edge", variables={"x": dict(type="Int", min=0, max=7)},
               expressions={"G": "x < 2", "A": "x < 4"})
    return b, [p, c], [g, a], ctx


def checks(result):
    return {f["check"]: f for f in result["findings"]}


class IpCrossConsistencyTest(unittest.TestCase):
    def test_directional_inclusion_and_no_mutation(self):
        b, e, clauses, ctx = fixture()
        before = deepcopy((b, e, clauses, ctx))
        result = compare_boundary(b, e, clauses, ctx)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(checks(result)["contract"]["reason"], "bounded_counterexample_search")
        self.assertEqual((b, e, clauses, ctx), before)
        ctx["expressions"] = {"G": "x < 4", "A": "x < 2"}
        result = compare_boundary(b, e, clauses, ctx)
        self.assertEqual(result["status"], "mismatch")
        self.assertEqual(checks(result)["contract"]["assessment"]["solver"]["witness"], {"x": 2})

    def test_structural_and_handshake_conflicts(self):
        b, e, clauses, ctx = fixture()
        e[1].update(width=16, resetPolarity="active_high", signedness="signed", byteOrder="big")
        e[0]["completion"] = "valid"
        result = checks(compare_boundary(b, e, clauses, ctx))
        for name in ("width", "reset", "signedness", "byteOrder", "handshake", "bitMapping"):
            self.assertEqual(result[name]["status"], "mismatch", name)

    def test_diagnostics_link_to_both_source_texts(self):
        b, e, clauses, ctx = fixture()
        result = compare_boundary(b, e, clauses, ctx)
        self.assertEqual(result["sources"]["producer"]["sourceText"], "producer spec text")
        self.assertEqual(result["sources"]["consumer"]["sourceText"], "consumer spec text")
        refs = checks(result)["width"]["sourceRefs"]
        self.assertEqual(refs["producer"], dict(endpointRef="p", sourceAnchors=["spec#L1"]))
        self.assertEqual(refs["consumer"], dict(endpointRef="c", sourceAnchors=["spec#L1"]))

    def test_scope_source_and_instance_gates(self):
        for field, value, reason in (
            ("profile", "other", "scope_unconfirmed_or_differs"),
            ("instanceRef", "top.a", "distinct_instances_unconfirmed"),
            ("sourceAnchors", [], "source_unconfirmed"),
            ("sourceText", "", "source_text_unconfirmed"),
        ):
            b, e, clauses, ctx = fixture()
            e[1][field] = value
            result = compare_boundary(b, e, clauses, ctx)
            self.assertEqual((result["status"], result["reason"]), ("unknown", reason))
        b, e, clauses, ctx = fixture()
        self.assertEqual(compare_boundary(b, e + [e[1]], clauses, ctx)["reason"],
                         "endpoint_unresolved_or_ambiguous")
        b["adapterRef"] = "bridge"
        self.assertEqual(compare_boundary(b, e, clauses, ctx)["reason"], "adapter_contract_not_supported")

    def test_unknown_and_vacuous_contracts(self):
        b, e, clauses, ctx = fixture()
        clauses[0]["lifecycle"] = "draft"
        self.assertEqual(checks(compare_boundary(b, e, clauses, ctx))["contract"]["reason"], "unapproved_clause")
        clauses[0]["lifecycle"] = "approved"
        ctx["expressions"]["G"] = "x < 0"
        result = checks(compare_boundary(b, e, clauses, ctx))["contract"]
        self.assertEqual((result["status"], result["reason"]), ("unknown", "contract_feasibility_unconfirmed"))
        del e[1]["domainRefs"]
        self.assertEqual(checks(compare_boundary(b, e, clauses, ctx))["domain"]["status"], "unknown")

    def test_reverse_traffic_has_own_binding(self):
        b, e, clauses, ctx = fixture()
        e += [dict(e[0], id="ready_out", instanceRef="top.b"),
              dict(e[1], id="ready_in", instanceRef="top.a")]
        reverse = dict(b, id="reverse", producerRef="ready_out", consumerRef="ready_in")
        result = compare_boundary(b, e, clauses, ctx, reverse)
        self.assertEqual(result["reverse"]["bindingRef"], "reverse")
        self.assertEqual(result["status"], "unknown")  # no reverse clauses
        reverse["producerRef"] = "p"
        self.assertEqual(compare_boundary(b, e, clauses, ctx, reverse)["reverse"]["reason"],
                         "reverse_scope_or_endpoints_differ")


if __name__ == "__main__":
    unittest.main()
