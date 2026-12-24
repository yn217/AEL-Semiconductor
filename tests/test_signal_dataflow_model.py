import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import signal_dataflow as sd

SEL = {"kind": "packed_slice", "msb": 7, "lsb": 4}
QUERY = {"snapshotId": "s1", "profileId": "p1", "instanceRef": "top.u0", "signalRef": "data", "selection": SEL,
         "direction": "upstream", "maxDepth": 3, "nodeBudget": 10, "includeControl": True, "stopAtSequential": True}


def EP(inst):
    return {"instanceRef": inst, "portOrSignalRef": "data", "selection": {"kind": "whole"}}


EDGE = {"dependencyRef": "dep1", "fromEndpoint": EP("top.u0"), "toEndpoint": EP("top.u1"), "kind": "data",
        "guardRefs": ["g1"], "certainty": "exact", "boundary": None, "sourceSpans": [{"file": "a.sv", "line": 1}]}


def mod(base, **kw):
    d = copy.deepcopy(base)
    d.update(kw)
    return d


class SignalDataflowModel(unittest.TestCase):
    def test_query_normal(self):
        q = sd.parse_query(QUERY)
        self.assertEqual(q.selection.msb, 7)
        self.assertEqual(q.direction, "upstream")

    def test_query_errors(self):
        bad = [mod(QUERY, direction="sideways"), mod(QUERY, maxDepth=0), mod(QUERY, maxDepth=True),
               mod(QUERY, nodeBudget=-1), mod(QUERY, includeControl="yes"), mod(QUERY, snapshotId=""),
               mod(QUERY, selection={"kind": "bogus"}), mod(QUERY, selection={"kind": "whole", "msb": 1}),
               mod(QUERY, selection={"kind": "packed_slice", "msb": 1}), mod(QUERY, extra=1),
               {k: v for k, v in QUERY.items() if k != "profileId"}]
        for q in bad:
            with self.subTest(q=q), self.assertRaises(sd.ContractError):
                sd.parse_query(q)

    def test_selection_kinds(self):
        for s in ({"kind": "whole"}, {"kind": "dynamic"}, {"kind": "unpacked_index", "index": 2}, SEL,
                  {"kind": "packed_slice", "msb": 0, "lsb": 7}):
            sd.parse_selection(s)

    def test_edge_kinds_and_certainty(self):
        for k in sd.EDGE_KINDS:
            self.assertEqual(sd.parse_edge(mod(EDGE, kind=k)).kind, k)
        for c in sd.CERTAINTIES:
            self.assertEqual(sd.parse_edge(mod(EDGE, certainty=c)).certainty, c)
        for bad in (mod(EDGE, kind="x"), mod(EDGE, certainty="likely"), mod(EDGE, guardRefs="g"),
                    mod(EDGE, sourceSpans=[1]), mod(EDGE, boundary=""), mod(EDGE, dependencyRef="")):
            with self.subTest(bad=bad), self.assertRaises(sd.ContractError):
                sd.parse_edge(bad)

    def test_same_name_different_instance_is_distinct(self):
        self.assertNotEqual(sd.parse_endpoint(EP("top.u0")), sd.parse_endpoint(EP("top.u1")))

    def test_dynamic_select_not_exact(self):
        dyn = {"instanceRef": "top", "portOrSignalRef": "m", "selection": {"kind": "dynamic"}}
        with self.assertRaises(sd.ContractError):
            sd.parse_edge(mod(EDGE, fromEndpoint=dyn))
        self.assertEqual(sd.parse_edge(mod(EDGE, fromEndpoint=dyn, certainty="conservative")).certainty, "conservative")

    def test_structural_result_checks(self):
        r = sd.parse_structural_result(QUERY, [EDGE], snapshot_id="s1", profile_id="p1")
        self.assertEqual(r.result_type, "structural")
        self.assertNotIsInstance(r, sd.PropagationObservation)
        self.assertEqual(sd.PropagationObservation.result_type, "measured")
        with self.assertRaises(sd.ContractError):
            sd.parse_structural_result(QUERY, [EDGE], snapshot_id="s2")
        with self.assertRaises(sd.ContractError):
            sd.parse_structural_result(QUERY, [EDGE], profile_id="p2")
        with self.assertRaises(sd.ContractError):
            sd.parse_structural_result(mod(QUERY, nodeBudget=1), [EDGE, EDGE])
        with self.assertRaises(sd.ContractError):
            sd.parse_structural_result(mod(QUERY, includeControl=False), [mod(EDGE, kind="control")])

    def test_selection_kinds_match_docs_89_endpoint(self):
        text = (Path(__file__).resolve().parents[1] / "docs/89-semiconductor-ir.md").read_text(encoding="utf8")
        row = next(l for l in text.splitlines() if l.startswith("|Endpoint|"))
        self.assertIn("/".join(sd.SELECTION_KINDS), row)
        self.assertIn("instanceRef,portOrSignalRef,selection", row)


if __name__ == "__main__":
    unittest.main()
