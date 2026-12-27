import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from interface_contract import connections, evaluate_binding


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


def check(result, name):
    return next(f for f in result["findings"] if f["check"] == name)


def run(p, c, b=None, adapters=(), clauses=()):
    return evaluate_binding(b or bind(), [p, c], clauses, adapters)


def edge(instance, module, ports, **extra):
    return {"instance": instance, "module": module, "connectionMode": "named",
            "connections": [{"name": n, "expression": e} for n, e in ports],
            "connectionCount": len(ports), "artifactId": "A", "resolution": "resolved", **extra}


def page(items, **extra):
    return {"status": "available", "module": "top", "artifactId": "T", "items": items,
            "total": len(items), "start": 0, **extra}


class IfAt02SliceCorrespondence(unittest.TestCase):
    def test_correct_two_slice_mapping_is_ok(self):
        b = bind(bitMappings=[{"from": [0, 7], "to": [0, 7]}, {"from": [8, 15], "to": [8, 15]}])
        self.assertEqual(check(run(ep("p", "out", 16), ep("c", "in", 16), b), "bitMapping")["status"], "ok")

    def test_missing_slice_is_mismatch(self):
        b = bind(bitMappings=[{"from": [0, 7], "to": [0, 7]}])
        f = check(run(ep("p", "out", 16), ep("c", "in", 16), b), "bitMapping")
        self.assertEqual((f["status"], f["reason"]), ("mismatch", "consumer_slice_gap"))

    def test_duplicate_consumer_slice_is_mismatch(self):
        b = bind(bitMappings=[{"from": [0, 7], "to": [0, 7]}, {"from": [8, 15], "to": [0, 7]}])
        f = check(run(ep("p", "out", 16), ep("c", "in", 16), b), "bitMapping")
        self.assertEqual((f["status"], f["reason"]), ("mismatch", "slice_overlap"))


class IfAt03AdapterEvidence(unittest.TestCase):
    def setUp(self):
        self.c = ep("c", "in", 16)
        self.b = bind(adapterRef="pack", bitMappings=[{"from": [0, 7], "to": [0, 15]}])
        self.spec = {"packing": "lo_first", "byteEnable": "declared", "ordering": "in_order",
                     "lifecycle": "approved", "snapshot": "s1", "profile": "p1",
                     "sourceAnchorRefs": ["adapter.md#L1"]}

    def width(self, adapters):
        return check(run(ep("p", "out", 8), self.c, self.b, adapters), "width")

    def test_documented_adapter_is_ok(self):
        self.assertEqual(self.width({"pack": self.spec})["status"], "ok")

    def test_adapter_without_source_anchor_is_unknown(self):
        spec = {k: v for k, v in self.spec.items() if k != "sourceAnchorRefs"}
        f = self.width({"pack": spec})
        self.assertEqual((f["status"], f["reason"]), ("unknown", "width_adapter_source_anchor_missing"))

    def test_adapter_name_only_is_not_ok(self):
        self.assertNotEqual(self.width(["pack"])["status"], "ok")


class IfAt04Handshake(unittest.TestCase):
    def test_matching_rules_are_ok(self):
        p = ep("p", "out", completion="valid&&ready")
        c = ep("c", "in", accept="valid&&ready")
        self.assertEqual(check(run(p, c), "handshake")["status"], "ok")

    def test_valid_only_completion_against_ready_accept_is_mismatch(self):
        p = ep("p", "out", completion="valid")
        c = ep("c", "in", accept="valid&&ready")
        r = run(p, c)
        f = check(r, "handshake")
        self.assertEqual((f["status"], f["reason"]), ("mismatch", "producer_completes_on_valid_consumer_needs_ready"))
        self.assertEqual(r["status"], "mismatch")

    def test_missing_rule_is_unknown(self):
        self.assertEqual(check(run(ep("p", "out"), ep("c", "in")), "handshake")["status"], "unknown")


class IfAt07NavigationData(unittest.TestCase):
    def test_each_endpoint_carries_its_source_anchor(self):
        items = [edge("a", "x", [("p", "n")], sourceAnchors=["a.md#L3"]),
                 edge("b", "y", [("q", "n")], sourceAnchors=["b.md#L9"])]
        endpoints = connections(page(items))["items"][0]["endpoints"]
        self.assertEqual([e.get("sourceAnchors") for e in endpoints], [["a.md#L3"], ["b.md#L9"]])

    # 未達: spec/SVA側は審査済み契約データが無く unknown のまま。失敗として残す。
    @unittest.expectedFailure
    def test_spec_and_sva_sides_are_navigable(self):
        items = [edge("a", "x", [("p", "n")]), edge("b", "y", [("q", "n")])]
        sides = connections(page(items))["items"][0]["sides"]
        self.assertEqual((sides["spec"], sides["sva"]), ("available", "available"))


class IfAt08ProfileReevaluation(unittest.TestCase):
    def test_items_carry_the_profile_they_were_evaluated_under(self):
        items = [edge("a", "x", [("p", "n")]), edge("b", "y", [("q", "n")])]
        r1 = connections(page(items, snapshot="s1", profile="p1"))
        r2 = connections(page(items, snapshot="s1", profile="p2"))
        self.assertEqual(r1["items"][0]["context"], {"snapshot": "s1", "profile": "p1"})
        self.assertNotEqual(r1["items"][0]["context"], r2["items"][0]["context"])
        self.assertEqual(r2["profile"], "p2")


if __name__ == "__main__":
    unittest.main()
