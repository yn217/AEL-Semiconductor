import unittest
from types import MappingProxyType

from signal_dataflow import ContractError, explore_contract, parse_edge
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_signal_dataflow_exploration import cep, cedge, cq, edge, ep, q
from signal_dataflow import build_index, explore, build_snapshot_index, explore_snapshot


class MappingRegressionTest(unittest.TestCase):
    def test_read_only_snapshot_and_unpacked_elements(self):
        def ep_node(signal, index):
            return {"kind": "Endpoint", "instanceRef": "u0", "portOrSignalRef": signal,
                    "selection": {"kind": "unpacked_index", "index": index}}
        nodes = {"a0": ep_node("a", 0), "a1": ep_node("a", 1), "b0": ep_node("b", 0),
                 "b1": ep_node("b", 1),
                 "d0": {"kind": "Dependency", "fromRef": "a0", "toRef": "b0", "dependencyKind": "data", "certainty": "exact"},
                 "d1": {"kind": "Dependency", "fromRef": "a1", "toRef": "b1", "dependencyKind": "data", "certainty": "exact"},
                 "clk": {"kind": "Dependency", "fromRef": "a0", "toRef": "b0", "dependencyKind": "clock", "certainty": "exact"}}
        snapshot = MappingProxyType({"snapshotId": "s1", "profileId": "p1", "nodes": MappingProxyType(nodes),
                                     "indexes": {"signalToLoads": {"a": ("d0", "d1")}}})
        index = build_snapshot_index(snapshot)
        result = explore_snapshot(cq(signalRef="a", selection={"kind": "unpacked_index", "index": 1}, includeControl=True), index)
        self.assertEqual([e["dependencyRef"] for e in result["edges"]], ["d1"])
        result = explore_snapshot(cq(signalRef="a", selection={"kind": "unpacked_index", "index": 0}, includeControl=True), index)
        self.assertEqual({e["dependencyRef"] for e in result["edges"]}, {"d0", "clk"})

    def test_budget_counts_distinct_nodes_not_edges(self):
        edges = [edge("e1", ep("u0", "a", (0, 0)), ep("u0", "b", (0, 0)), certainty="exact"),
                 edge("e2", ep("u0", "a", (0, 0)), ep("u0", "b", (0, 0)), certainty="exact")]
        result = explore(build_index(edges), q(selection=(0, 0), nodeBudget=2))
        self.assertEqual(result["status"], "ready")
        self.assertEqual(len(result["edges"]), 2)

    def test_snapshot_reverse_index_and_version_guard(self):
        def endpoint(signal, left=3, right=0):
            return {"kind": "Endpoint", "instanceRef": "u0", "portOrSignalRef": signal,
                    "selection": {"kind": "packed_slice", "left": left, "right": right}}
        snapshot = {"snapshotId": "s1", "profileId": "p1", "nodes": {
            "a1": endpoint("a"), "b1": endpoint("b"),
            "c1": {"kind": "Connection", "sourceEndpoints": ["a1"], "targetEndpoints": ["b1"],
                   "bitMapping": [{"sourceEndpointId": "a1", "targetEndpointId": "b1",
                                   "sourceLsbOffset": 0, "targetLsbOffset": 0, "length": 4,
                                   "order": "reverse"}]}},
            "indexes": {"signalToLoads": {"u0/a": ["c1"]}, "signalToDrivers": {"u0/b": ["c1"]}}}
        index = build_snapshot_index(snapshot)
        result = explore_snapshot(cq(selection={"kind": "packed_slice", "msb": 1, "lsb": 0}), index)
        self.assertIn(("u0", "b", (2, 3), "down"), result["visited"])
        with self.assertRaises(ContractError):
            explore_snapshot(cq(profileId="other"), index)

    def test_contract_mapping_and_ascending_indices(self):
        asc = {"kind": "packed_slice", "msb": 0, "lsb": 7}
        desc = {"kind": "packed_slice", "msb": 7, "lsb": 0}
        dep = cedge("e", cep("u0", "a", asc), cep("u0", "b", desc),
                    bitMapping=[{"sourceLsbOffset": 0, "targetLsbOffset": 0,
                                 "length": 8, "order": "reverse"}])
        query = cq(selection={"kind": "packed_slice", "msb": 7, "lsb": 6})
        result = explore_contract(query, [dep], snapshot_id="s1", profile_id="p1")
        self.assertIn(("u0", "b", (6, 7), "down"), result["visited"])
        bad = dict(dep, bitMapping=[{"sourceLsbOffset": 1, "targetLsbOffset": 0,
                                    "length": 8, "order": "forward"}])
        with self.assertRaises(ContractError):
            parse_edge(bad)

    def test_diamond_is_not_a_cycle_and_depth_does_not_emit_extra_edge(self):
        edges = [edge(str(i), ep("u0", a, (0, 0)), ep("u0", b, (0, 0)), certainty="exact")
                 for i, (a, b) in enumerate([("a", "b"), ("a", "c"), ("b", "d"), ("c", "d")])]
        result = explore(build_index(edges), q(selection=(0, 0)))
        self.assertEqual(result["cycles"], [])
        limited = explore(build_index(edges), q(selection=(0, 0), maxDepth=1))
        self.assertEqual(len(limited["edges"]), 2)
        self.assertEqual(limited["reason"], "maxDepth")
