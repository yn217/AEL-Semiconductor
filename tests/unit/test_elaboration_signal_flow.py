import unittest

from sael.analysis.elaboration_signal_flow import endpoint_page, project, query
from sael.analysis.signal_dataflow import ContractError


def fixture():
    top = [{"kind": "instance", "name": "top"}]
    child = top + [{"kind": "instance", "name": "u"}]
    def item(text):
        return dict(text=text, span=dict(artifactId="RTL", start=1, end=2))
    return dict(profileId="P", items=[
        dict(active=True, pathSegments=top, processes=[dict(kind="continuous", lhs=item("b"), rhs=item("a"))]),
        dict(active=True, pathSegments=child, processes=[], connections=[dict(port="i", direction="input",
             state="connected", actualText="b", actualWidth=1, formalWidth=1)])])


class ElaborationSignalFlowTest(unittest.TestCase):
    def test_endpoint_paging_and_search_reach_beyond_first_page(self):
        p = dict(snapshotId="S", profileId="P", omitted=[],
                 endpoints=[("u" + str(i), "sig" + str(i)) for i in range(120)],
                 labels={"u119": "top.special"})
        first = endpoint_page(p, limit=100)
        self.assertEqual((len(first["endpoints"]), first["nextOffset"]), (100, 100))
        self.assertEqual(endpoint_page(p, offset=100)["endpoints"][-1]["signalRef"], "sig119")
        found = endpoint_page(p, search="SPECIAL")
        self.assertEqual((found["total"], found["endpoints"][0]["instanceRef"]), (1, "u119"))
        for kwargs in (dict(offset=-1), dict(limit=501), dict(search="x" * 129)):
            with self.assertRaises(ValueError):
                endpoint_page(p, **kwargs)

    def test_real_connection_and_process_projection_is_snapshot_pinned(self):
        p = project(fixture(), "S", "P")
        top = next(i for i, s in p["endpoints"] if s == "a")
        q = dict(snapshotId="S", profileId="P", instanceRef=top, signalRef="a", selection={"kind": "whole"},
                 direction="downstream", maxDepth=4, nodeBudget=20, includeControl=True, stopAtSequential=True)
        result = query(p, q)
        self.assertEqual(result["resultType"], "structural")
        self.assertEqual([e["kind"] for e in result["edges"]], ["data", "connect"])
        self.assertTrue(all(e["certainty"] == "conservative" for e in result["edges"]))
        self.assertEqual(result["edges"][0]["sourceSpans"][0]["artifactId"], "RTL")
        with self.assertRaises(ContractError):
            query(p, dict(q, profileId="other"))
        with self.assertRaises(ContractError):
            project(fixture(), "S", "other")

    def test_unknown_connection_does_not_create_a_wire(self):
        data = fixture()
        data["items"][1]["connections"][0]["direction"] = "inout"
        p = project(data, "S", "P")
        self.assertTrue(p["omitted"])
        self.assertFalse(any(e["kind"] == "connect" for edges in p["index"]["down"].values() for e in edges))
