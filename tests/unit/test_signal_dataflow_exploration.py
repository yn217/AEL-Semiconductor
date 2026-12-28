import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from signal_dataflow import ContractError, build_index, explore, explore_contract


def ep(inst, sig, rng=None, dynamic=False):
    return {"instanceRef": inst, "signalRef": sig, "range": rng, "dynamic": dynamic}


def edge(ref, f, t, **kw):
    return {"dependencyRef": ref, "fromEndpoint": f, "toEndpoint": t, **kw}


def q(**kw):
    return {"instanceRef": "u0", "signalRef": "a", "selection": None, "direction": "down",
            "maxDepth": 8, "nodeBudget": 1000, "includeControl": False, **kw}


class ExplorationTest(unittest.TestCase):
    def run_q(self, edges, expand=(), **kw):
        return explore(build_index(edges), q(**kw), expand)

    def test_same_name_instances_separate(self):
        edges = [edge("e1", ep("u0", "a", (0, 7)), ep("u0", "b", (0, 7))),
                 edge("e2", ep("u1", "a", (0, 7)), ep("u1", "b", (0, 7)))]
        result = self.run_q(edges, selection=(0, 7))
        self.assertEqual([e["dependencyRef"] for e in result["edges"]], ["e1"])

    def test_partial_slice_and_reverse_order(self):
        edges = [edge("e1", ep("u0", "a", (0, 7)), ep("u0", "b", (0, 7)), certainty="exact",
                      bitMapping=[{"sourceLsbOffset": 0, "targetLsbOffset": 0, "length": 8,
                                   "order": "reverse"}])]
        result = self.run_q(edges, selection=(0, 1))
        self.assertEqual(len(result["edges"]), 1)
        self.assertIn(("u0", "b", (6, 7), "down"), result["visited"])
        self.assertEqual(self.run_q(edges, selection=(8, 9))["edges"], [])

    def test_non_overlapping_slice_not_followed(self):
        edges = [edge("e1", ep("u0", "a", (4, 7)), ep("u0", "b", (0, 3)), certainty="exact")]
        self.assertEqual(self.run_q(edges, selection=(0, 3))["edges"], [])
        r = self.run_q(edges, selection=(5, 6))
        self.assertIn(("u0", "b", (1, 2), "down"), r["visited"])

    def test_dynamic_and_unknown_width_conservative(self):
        edges = [edge("e1", ep("u0", "a", (0, 7), dynamic=True), ep("u0", "b", (0, 7)),
                      certainty="exact"),
                 edge("e2", ep("u0", "a", None), ep("u0", "c", None), certainty="exact")]
        r = self.run_q(edges, selection=(0, 1))
        self.assertEqual({e["certainty"] for e in r["edges"]}, {"conservative"})

    def test_unknown_certainty_not_upgraded(self):
        edges = [edge("e1", ep("u0", "a", (0, 7)), ep("u0", "b", (0, 7)), certainty="unknown")]
        self.assertEqual(self.run_q(edges, selection=(0, 7))["edges"][0]["certainty"], "unknown")
        self.assertEqual(self.run_q([edge("e", ep("u0", "a"), ep("u0", "b"))])["edges"][0]["certainty"],
                         "unknown")

    def test_unspecified_limits_are_required_not_defaulted(self):
        edges = [edge("e1", ep("u0", "a", (0, 0)), ep("u0", "b", (0, 0)), certainty="exact")]
        for field in ("direction", "maxDepth", "nodeBudget", "includeControl"):
            query = q(selection=(0, 0))
            del query[field]
            with self.assertRaises(ValueError, msg=field):
                explore(build_index(edges), query)
        with self.assertRaises(ValueError):
            self.run_q(edges, includeControl="no")
        with self.assertRaises(ValueError):
            self.run_q(edges, maxDepth=True)

    def test_missing_or_invalid_kind_is_not_assumed_data(self):
        edges = [edge("e1", ep("u0", "a", (0, 0)), ep("u0", "b", (0, 0)), certainty="exact")]
        self.assertIsNone(self.run_q(edges, selection=(0, 0))["edges"][0]["kind"])
        bad = [edge("e1", ep("u0", "a", (0, 0)), ep("u0", "b", (0, 0)), kind="data2", certainty="exact")]
        with self.assertRaises(ValueError):
            self.run_q(bad, selection=(0, 0))

    def test_unknown_selection_or_width_is_not_exact(self):
        edges = [edge("e1", ep("u0", "a", (0, 7)), ep("u0", "b", (0, 7)), certainty="exact")]
        self.assertEqual(self.run_q(edges, selection=None)["edges"][0]["certainty"], "conservative")
        mixed = [edge("e1", ep("u0", "a", (0, 7)), ep("u0", "b", (0, 7)), certainty="unknown")]
        self.assertEqual(self.run_q(mixed, selection=None)["edges"][0]["certainty"], "unknown")

    def test_guard_absent_gives_no_guard_status(self):
        edges = [edge("e1", ep("u0", "a", (0, 0)), ep("u0", "b", (0, 0)), certainty="exact")]
        e = self.run_q(edges, selection=(0, 0))["edges"][0]
        self.assertIsNone(e["guardStatus"])
        self.assertEqual(e["guardRefs"], [])

    def test_ff_boundary_stops_then_expands(self):
        edges = [edge("e1", ep("u0", "a", (0, 0)), ep("u0", "r", (0, 0)), boundary="ff", certainty="exact"),
                 edge("e2", ep("u0", "r", (0, 0)), ep("u0", "z", (0, 0)), certainty="exact")]
        r = self.run_q(edges, selection=(0, 0))
        self.assertEqual([e["dependencyRef"] for e in r["edges"]], ["e1"])
        self.assertEqual(r["frontier"][0]["dependencyRef"], "e1")
        r = self.run_q(edges, expand={"e1"}, selection=(0, 0))
        self.assertEqual([e["dependencyRef"] for e in r["edges"]], ["e1", "e2"])
        r = self.run_q(edges, selection=(0, 0), stopAtSequential=False)
        self.assertEqual(len(r["edges"]), 2)

    def test_cycle_terminates_and_reported(self):
        edges = [edge("e1", ep("u0", "a", (0, 0)), ep("u0", "b", (0, 0)), certainty="exact"),
                 edge("e2", ep("u0", "b", (0, 0)), ep("u0", "a", (0, 0)), certainty="exact")]
        r = self.run_q(edges, selection=(0, 0))
        self.assertTrue(r["cycles"])
        self.assertEqual(r["status"], "ready")

    def test_cycle_across_bfs_branches_is_reported(self):
        point = lambda name: ep("u0", name, (0, 0))
        edges = [edge(ref, point(a), point(b), certainty="exact")
                 for ref, a, b in (("ab", "a", "b"), ("ac", "a", "c"),
                                   ("bc", "b", "c"), ("cb", "c", "b"))]
        result = self.run_q(edges, selection=(0, 0))
        self.assertEqual(len(result["edges"]), 4)
        self.assertTrue(result["cycles"])

    def test_mux_guard_is_condition_only(self):
        edges = [edge("e1", ep("u0", "a", (0, 0)), ep("u0", "y", (0, 0)), guardRefs=["sel"], certainty="exact")]
        e = self.run_q(edges, selection=(0, 0))["edges"][0]
        self.assertEqual(e["guardRefs"], ["sel"])
        self.assertEqual(e["guardStatus"], "condition_not_selection")
        self.assertNotIn("selected", e)

    def test_control_edges_and_upstream(self):
        edges = [edge("c1", ep("u0", "en", (0, 0)), ep("u0", "a", (0, 0)), kind="control", certainty="exact"),
                 edge("d1", ep("u0", "x", (0, 0)), ep("u0", "a", (0, 0)), certainty="exact")]
        r = self.run_q(edges, direction="up", selection=(0, 0))
        self.assertEqual([e["dependencyRef"] for e in r["edges"]], ["d1"])
        r = self.run_q(edges, direction="up", selection=(0, 0), includeControl=True)
        self.assertEqual(len(r["edges"]), 2)

    def test_limits_and_invalid(self):
        edges = [edge("e0", ep("u0", "a", (0, 0)), ep("u0", "s1", (0, 0)), certainty="exact")]
        edges += [edge(f"e{i}", ep("u0", f"s{i}", (0, 0)), ep("u0", f"s{i+1}", (0, 0)), certainty="exact")
                  for i in range(1, 5)]
        r = self.run_q(edges, selection=(0, 0), maxDepth=1)
        self.assertEqual((r["status"], r["reason"]), ("partial", "maxDepth"))
        r = self.run_q(edges, selection=(0, 0), nodeBudget=2)
        # The root consumes one of the two node slots.
        self.assertEqual((r["status"], r["reason"], len(r["edges"])), ("partial", "nodeBudget", 1))
        with self.assertRaises(ValueError):
            self.run_q(edges, direction="sideways")
        with self.assertRaises(ValueError):
            self.run_q(edges, nodeBudget=0)


def cep(inst, sig, sel):
    return {"instanceRef": inst, "portOrSignalRef": sig, "selection": sel}


def cedge(ref, f, t, **kw):
    d = {"dependencyRef": ref, "fromEndpoint": f, "toEndpoint": t, "kind": "data", "guardRefs": [],
         "certainty": "exact", "boundary": None, "sourceSpans": []}
    d.update(kw)
    return d


def cq(**kw):
    d = {"snapshotId": "s1", "profileId": "p1", "instanceRef": "u0", "signalRef": "a",
         "selection": {"kind": "packed_slice", "msb": 3, "lsb": 0}, "direction": "downstream",
         "maxDepth": 8, "nodeBudget": 100, "includeControl": False, "stopAtSequential": True}
    d.update(kw)
    return d


class ContractFormExplorationTest(unittest.TestCase):
    def go(self, edges, **kw):
        return explore_contract(cq(**kw), edges, snapshot_id="s1", profile_id="p1")

    def test_contract_edges_are_walked(self):
        s = {"kind": "packed_slice", "msb": 3, "lsb": 0}
        edges = [cedge("e1", cep("u0", "a", s), cep("u0", "b", s)),
                 cedge("e2", cep("u0", "b", s), cep("u1", "c", s), guardRefs=["sel"])]
        r = self.go(edges)
        self.assertEqual([e["dependencyRef"] for e in r["edges"]], ["e1", "e2"])
        self.assertEqual(r["edges"][1]["guardStatus"], "condition_not_selection")
        self.assertEqual((r["snapshotId"], r["profileId"]), ("s1", "p1"))
        up = self.go(edges, instanceRef="u1", signalRef="c", direction="upstream")
        self.assertEqual([e["dependencyRef"] for e in up["edges"]], ["e2", "e1"])

    def test_contract_whole_and_dynamic_are_not_exact(self):
        whole = {"kind": "whole"}
        r = self.go([cedge("e1", cep("u0", "a", whole), cep("u0", "b", whole))])
        self.assertEqual(r["edges"][0]["certainty"], "conservative")
        dyn = {"kind": "dynamic"}
        r = self.go([cedge("e1", cep("u0", "a", dyn), cep("u0", "b", dyn), certainty="conservative")])
        self.assertEqual(r["edges"][0]["certainty"], "conservative")
        r = self.go([cedge("e1", cep("u0", "a", dyn), cep("u0", "b", dyn), certainty="unknown")])
        self.assertEqual(r["edges"][0]["certainty"], "unknown")

    def test_contract_boundary_stops(self):
        s = {"kind": "packed_slice", "msb": 0, "lsb": 0}
        edges = [cedge("e1", cep("u0", "a", s), cep("u0", "r", s), boundary="ff"),
                 cedge("e2", cep("u0", "r", s), cep("u0", "z", s))]
        q = {"selection": s}
        self.assertEqual(len(self.go(edges, **q)["edges"]), 1)
        r = explore_contract(cq(**q), edges, snapshot_id="s1", profile_id="p1", expand={"e1"})
        self.assertEqual(len(r["edges"]), 2)

    def test_snapshot_and_profile_mismatch_rejected(self):
        with self.assertRaises(ContractError):
            explore_contract(cq(snapshotId="s2"), [], snapshot_id="s1", profile_id="p1")
        with self.assertRaises(ContractError):
            explore_contract(cq(profileId="p2"), [], snapshot_id="s1", profile_id="p1")

    def test_contract_malformed_inputs_rejected(self):
        s = {"kind": "whole"}
        with self.assertRaises(ContractError):
            self.go({"not": "a list"})
        with self.assertRaises(ContractError):
            self.go([cedge("e1", cep("u0", "a", s), cep("u0", "b", s), certainty="maybe")])
        with self.assertRaises(ContractError):
            self.go([], direction="both")
        with self.assertRaises(ContractError):
            self.go([cedge("e1", cep("u0", "a", {"kind": "dynamic"}), cep("u0", "b", s))])

    def test_width_mismatch_without_bitmapping_is_unknown(self):
        edges = [edge("e1", ep("u0", "a", (0, 7)), ep("u0", "b", (0, 3)), certainty="exact")]
        r = explore(build_index(edges), q(selection=(0, 1)))
        self.assertEqual(r["edges"][0]["certainty"], "unknown")


if __name__ == "__main__":
    unittest.main()
