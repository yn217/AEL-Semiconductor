import unittest

from sael.analysis.elaboration_signal_flow import project, query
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
