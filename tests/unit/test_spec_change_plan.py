"""SEC-028 candidate: matching, classification, impact propagation, inheritance, manifest and oracle comparison on a fictional FIFO fixture."""
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import spec_change_plan as sp

OLD = {"revision": "REV-A", "sources": {
    "S1": {"text": "Write is not accepted when Full.", "parent": "C1"},
    "S2": {"text": "Read pops the entry.", "parent": "C1"},
    "S3": {"text": "Depth is 16.", "parent": "C2"},
    "S4": {"text": "Reset clears pointers.", "parent": "C2"}}}
NEW = {"revision": "REV-B", "sources": {
    "S1": {"text": "Write is accepted when Full if Read is accepted in the same cycle.", "parent": "C1"},
    "S2": {"text": "Read pops the entry.", "parent": "C1"},
    "S3": {"text": "Depth is 32.", "parent": "C2"},
    "S4": {"text": "Reset  clears pointers.", "parent": "C2"},
    "S5": {"text": "Debug exception for wr_en.", "parent": "C3"}}}
EDGES = [{"id": "E1", "from": "OBL-1", "to": "S1"}, {"id": "E2", "from": "REQ-1", "to": "OBL-1"},
         {"id": "E3", "from": "SVA-1", "to": "REQ-1"}, {"id": "E4", "from": "REQ-1", "to": "SVA-1"},
         {"id": "E5", "from": "OBL-2", "to": "S2"}]
TARGETS = {"OBL-1": {}, "REQ-1": {}, "SVA-1": {}, "OBL-2": {}, "OBL-3": {},
           "NEG-1": {"kind": "NEGATIVE", "searchScope": ["S5"]}}
PROVEN = {"OBL-2": {"inputDigest": "i2", "dependencyDigest": "d2", "evaluator": "v1", "policy": "POL"}}


class T(unittest.TestCase):
    def test_layout_changes_are_not_silently_unchanged(self):
        matched = sp.match_sources({'S': {'text': 'A B'}}, {'S': {'text': 'A\nB'}})
        self.assertEqual(matched['S']['state'], 'MODIFIED')

    def test_operator_and_japanese_changes_are_not_wording_only(self):
        self.assertIn("CHG-005", sp.classify("MODIFIED", "count <= limit", "count < limit"))
        self.assertNotIn("CHG-004", sp.classify("MODIFIED", "書き込みを許可する", "書き込みを許可しない"))
        self.assertEqual(sp.classify("MODIFIED", "count  <= limit", "count <= limit"), ["CHG-004"])

    def plan(self, **kw):
        return sp.plan(OLD, NEW, EDGES, TARGETS, proven=PROVEN, **kw)

    def test_matching_and_classification(self):
        m = sp.match_sources(OLD["sources"], NEW["sources"])
        self.assertEqual([m[k]["state"] for k in ("S1", "S2", "S3", "S4", "S5")],
                         ["MODIFIED", "UNCHANGED", "MODIFIED", "MODIFIED", "ADDED"])
        kinds = {c["sourceId"]: c["kinds"] for c in self.plan()["changes"]}
        self.assertIn("CHG-010", kinds["S3"])
        self.assertEqual(kinds["S5"], ["CHG-001"])
        self.assertTrue(set(kinds["S1"]) <= sp.CHANGE_KINDS)
        self.assertEqual(sp.classify("MODIFIED", "Fix teh", "Fix teh"), ["CHG-004"])
        self.assertEqual(sp.classify("MODIFIED", "alpha", "beta"), ["CHG-024"])

    def test_move_split_merge_ambiguous(self):
        o = {"A": {"text": "t", "parent": "C1"}, "B": {"text": "u"}, "X": {"text": "x"}}
        n = {"A": {"text": "t", "parent": "C9"}, "B1": {"text": "u1", "lineage": ["B"]},
             "B2": {"text": "u2", "lineage": ["B"]}, "M": {"text": "xm", "lineage": ["X", "Z"]}}
        m = sp.match_sources(o, n)
        self.assertEqual(m["A"]["state"], "MOVED")
        self.assertEqual(m["B1"]["state"], "SPLIT")
        self.assertEqual(m["B"]["state"], "SPLIT")
        self.assertEqual(m["M"]["state"], "UNRESOLVED")
        self.assertIn("CHG-003", sp.classify("MOVED", "t", "t"))
        self.assertIn("CHG-021", sp.classify("MOVED", "t", "t", True))
        self.assertEqual(sp.match_sources({"A": {"text": None}}, {"A": {"text": "x"}})["A"]["state"], "UNRESOLVED")

    def test_propagation_with_cycle_and_paths(self):
        c = {i["targetRef"]: i for i in self.plan()["impacts"]}
        self.assertEqual(c["S1"]["classification"], "DIRECT_CHANGED")
        self.assertEqual(c["OBL-1"]["classification"], "INDIRECT_IMPACT")
        self.assertEqual(c["SVA-1"]["pathRefs"], ["E1", "E2", "E3"])
        self.assertEqual(c["OBL-2"]["classification"], "UNCHANGED_PROVEN")
        self.assertEqual(c["OBL-3"]["classification"], "UNRESOLVED")
        self.assertEqual(c["NEG-1"]["action"], "STALE_NEGATIVE")

    def test_frontier_and_incomplete_graph(self):
        p = self.plan(max_nodes=5)
        self.assertTrue(p["frontierRefs"])
        self.assertEqual(p["state"], "PARTIAL")
        self.assertNotIn("UNCHANGED_PROVEN", {i["classification"] for i in p["impacts"]})
        q = self.plan(graph_complete=False)
        self.assertEqual({i["targetRef"]: i["classification"] for i in q["impacts"]}["OBL-2"], "POTENTIAL_IMPACT")

    def test_inheritance(self):
        p = self.plan()
        cur = {"OBL-2": {"dependencyDigest": "d2", "artifactDigests": {"rtl": 1}, "evaluator": "v1"},
               "OBL-1": {"dependencyDigest": "d2", "artifactDigests": {"rtl": 1}, "evaluator": "v1"}}

        def ev(i, t, k="RESULT", **o):
            d = {"id": i, "target": t, "kind": k, **PROVEN["OBL-2"], "artifactDigests": {"rtl": 1}}
            d.update(o)
            return d
        cur["OBL-2"].update(PROVEN["OBL-2"])
        r = {x["oldEvidenceId"]: x for x in sp.inherit_evidence(p, [
            ev("A", "OBL-2"), ev("B", "OBL-1"), ev("C", "OBL-2", artifactDigests={"rtl": 2}),
            ev("D", "OBL-2", evaluator="v0"), ev("E", "OBL-2", "HUMAN_APPROVAL")], cur)}
        self.assertEqual(r["A"]["verdict"], "INHERITED_CANDIDATE")
        for k in "BCDE":
            self.assertEqual(r[k]["verdict"], "STALE", k)
        self.assertFalse(r["A"]["copiedAsNewResult"])
        cur["OBL-2"]["approvalPolicyAllows"] = True
        self.assertEqual(sp.inherit_evidence(p, [ev("E", "OBL-2", "HUMAN_APPROVAL")], cur)[0]["verdict"], "INHERITED_CANDIDATE")
        self.assertEqual(sp.inherit_evidence(p, [ev("F", "OBL-2", policy="old")], cur)[0]["verdict"], "STALE")
        self.assertEqual(sp.inherit_evidence(p, [{"id": "G", "target": "OBL-2"}], {})[0]["verdict"], "STALE")

    def test_context_changes_invalidate_same_text(self):
        old = {"revision": "A", "sources": {"S": {"text": "same", "assets": ["a"], "scope": "IP1"}}}
        new = {"revision": "B", "sources": {"S": {"text": "same", "assets": ["b"], "scope": "IP2"}}}
        p = sp.plan(old, new, [{"from": "R", "to": "S"}], {"R": {}})
        self.assertEqual(p["changes"][0]["kinds"], ["CHG-020", "CHG-021"])
        self.assertEqual(next(i for i in p["impacts"] if i["targetRef"] == "R")["classification"], "INDIRECT_IMPACT")

    def test_manifest_apply_and_oracle(self):
        p = self.plan()
        m = sp.reinjection_manifest(p, {"OBL-1": 1, "OBL-2": 1, "OLD": 1}, {"OBL-1": 1, "OBL-2": 1, "NEW": 1})
        st = {i["id"]: i for i in m["items"]}
        self.assertEqual((st["OBL-1"]["state"], st["OLD"]["state"], st["NEW"]["state"]), ("STALE", "SUPERSEDED", "PENDING"))
        self.assertFalse(st["OLD"]["denominator"])
        self.assertTrue(m["gatesInvalidated"] and not m["oldRevisionCoverageShown"])
        self.assertTrue(sp.reinjection_manifest(self.plan(max_nodes=5), {}, {})["denominatorProvisional"])
        d = p["snapshotDigest"]
        self.assertTrue(sp.apply_plan(p, d, "REV-B", True)["applied"])
        self.assertFalse(sp.apply_plan(p, d, "REV-B", False)["applied"])
        self.assertFalse(sp.apply_plan(p, "x", "REV-B", True)["applied"])
        self.assertFalse(sp.apply_plan(p, d, "REV-B", True, result_revision="REV-A")["applied"])
        self.assertFalse(sp.apply_plan(self.plan(max_nodes=5), d, "REV-B", True)["applied"])
        self.assertEqual(sp.compare_with_oracle(p, ["OBL-1", "S3"])["missed"], [])
        self.assertEqual(sp.compare_with_oracle(p, ["OBL-2"])["missed"], ["OBL-2"])

    def test_deterministic_and_scale(self):
        self.assertEqual(self.plan(), self.plan())
        for pages in (500, 1000, 2000):
            n = pages * 17
            o = {"sources": {f"S{i}": {"text": f"t{i}"} for i in range(n)}, "revision": "A"}
            nw = {"sources": {k: dict(v) for k, v in o["sources"].items()}, "revision": "B"}
            nw["sources"]["S0"]["text"] = "changed"
            edges = [{"from": f"O{i}", "to": f"S{i}"} for i in range(n)]
            t0 = time.perf_counter()
            r = sp.plan(o, nw, edges, {f"O{i}": {} for i in range(n)})
            dt = time.perf_counter() - t0
            hit = [i for i in r["impacts"] if i["classification"] in ("DIRECT_CHANGED", "INDIRECT_IMPACT")]
            self.assertEqual(len(hit), 2)
            print(f"  {pages} pages: {n} sources plan {dt:.2f}s")


if __name__ == "__main__":
    unittest.main()
