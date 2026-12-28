import unittest
from unittest.mock import patch

from sael.analysis import signal_dataflow as flow
from sael.analysis.elaboration_signal_flow import _connection_pairs, _relative_mapping, _endpoint
from sael.analysis import elaboration_signal_flow as projection


class SignalFlowBoundsTest(unittest.TestCase):
    def test_parallel_edges_and_filtered_scans_are_bounded(self):
        a = dict(instanceRef="u", signalRef="a", range=(0, 0), dynamic=False)
        b = dict(instanceRef="u", signalRef="b", range=(0, 0), dynamic=False)
        edges = [dict(dependencyRef=str(i), fromEndpoint=a, toEndpoint=b, kind="data",
                      certainty="exact", guardRefs=[], boundary=None) for i in range(20)]
        query = dict(instanceRef="u", signalRef="a", selection=(0, 0), direction="down",
                     maxDepth=2, nodeBudget=2, includeControl=False)
        with patch.object(flow, "MAX_RESULT_EDGES", 2):
            result = flow.explore(flow.build_index(edges), query)
        self.assertEqual((result["status"], result["reason"], len(result["edges"])), ("partial", "edgeBudget", 2))
        for edge in edges:
            edge["kind"] = "control"
        with patch.object(flow, "MAX_SCANNED_EDGES", 5):
            result = flow.explore(flow.build_index(edges), query)
        self.assertEqual((result["reason"], result["scannedEdges"], result["edges"]), ("scanBudget", 5, []))

    def test_connection_segments_do_not_create_cross_product(self):
        sources = [dict(endpointId="a", portOrSignalRef="a"), dict(endpointId="b", portOrSignalRef="b")]
        targets = [dict(endpointId="x", portOrSignalRef="x"), dict(endpointId="y", portOrSignalRef="y")]
        segments = [dict(sourceEndpointId="a", targetEndpointId="y"),
                    dict(sourceEndpointId="b", targetEndpointId="x")]
        pairs = _connection_pairs(dict(sourceEndpoints=sources, targetEndpoints=targets, bitMapping=segments))
        self.assertEqual([(s["endpointId"], t["endpointId"]) for s, t, _ in pairs], [("a", "y"), ("b", "x")])
        self.assertEqual(_connection_pairs(dict(sourceEndpoints=sources, targetEndpoints=targets, bitMapping=None)), [])

    def test_declared_reverse_slice_mapping_and_unknown_offsets(self):
        source = _endpoint("u", "a", dict(selection="packed_slice", low=4, high=7), dict(left=7, right=4))
        target = _endpoint("v", "b", dict(selection="packed_slice", low=0, high=3), dict(left=0, right=3))
        segment = dict(length=4, order="forward", sourceDeclaredRange=dict(left=7, right=4),
                       targetDeclaredRange=dict(left=0, right=3))
        self.assertTrue(target["reversed"])
        self.assertEqual(_relative_mapping(source, target, segment),
                         [dict(sourceLsbOffset=0, targetLsbOffset=0, length=4, order="forward")])
        self.assertIsNone(_relative_mapping(source, target, dict(segment, targetDeclaredRange=None)))

    def test_projection_limit_is_reported_to_queries(self):
        top = [dict(kind="instance", name="top")]
        child = top + [dict(kind="instance", name="u")]
        data = dict(profileId="P", items=[
            dict(active=True, pathSegments=top, processes=[dict(kind="continuous",
                 lhs=dict(text="b", span={}), rhs=dict(text="a", span={}))]),
            dict(active=True, pathSegments=child, processes=[], connections=[
                 dict(port="i", direction="input", state="connected", actualText="b",
                      actualWidth=1, formalWidth=1)])])
        with patch.object(projection, "MAX_PROJECTED_EDGES", 1):
            result = projection.project(data, "S", "P")
        self.assertTrue(result["projectionLimited"])
        instance = next(i for i, s in result["endpoints"] if s == "a")
        query = dict(snapshotId="S", profileId="P", instanceRef=instance, signalRef="a",
                     selection=dict(kind="whole"), direction="downstream", maxDepth=2, nodeBudget=10,
                     includeControl=False, stopAtSequential=True)
        self.assertEqual(projection.query(result, query)["reason"], "projectionBudget")

    def test_process_slices_and_orientation_survive_projection(self):
        data = dict(profileId="P", items=[dict(active=True, pathSegments=[dict(kind="instance", name="top")],
            processes=[dict(kind="continuous", lhs=dict(text="b[0:3]", span={}),
                            rhs=dict(text="a[7:4]", span={}))])])
        result = projection.project(data, "S", "P")
        instance = next(i for i, s in result["endpoints"] if s == "a")
        query = dict(snapshotId="S", profileId="P", instanceRef=instance, signalRef="a",
                     selection=dict(kind="packed_slice", msb=5, lsb=4), direction="downstream",
                     maxDepth=2, nodeBudget=10, includeControl=False, stopAtSequential=True)
        traced = projection.query(result, query)
        self.assertIn((instance, "b", (2, 3), "down"), traced["visited"])
        self.assertTrue(traced["edges"][0]["toEndpoint"]["reversed"])


if __name__ == "__main__":
    unittest.main()
