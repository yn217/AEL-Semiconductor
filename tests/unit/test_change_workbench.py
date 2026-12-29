import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import change_workbench as change


class ChangeWorkbenchTests(unittest.TestCase):
    def test_graph_delta_seeds_deleted_edges_without_resurrecting_old_ordinals(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp, ".sael", "coverage")
            folder.mkdir(parents=True)
            graph = sqlite3.connect(folder / "semantic-graph.sqlite3")
            graph.executescript("""
                CREATE TABLE versions(binding TEXT,version INTEGER,body TEXT);
                CREATE TABLE graph_edges(binding TEXT,version INTEGER,ordinal INTEGER,src TEXT,dst TEXT,body TEXT);
                INSERT INTO versions VALUES ('b',1,'{}'),('b',2,'{}'),('b',3,NULL);
            """)
            for version, ordinal, src, dst in ((1, 0, "a", "b"), (1, 1, "b", "c"),
                                               (2, 0, "a", "b"), (3, 0, "a", "d")):
                graph.execute("INSERT INTO graph_edges VALUES (?,?,?,?,?,?)",
                              ("b", version, ordinal, src, dst, '{"edgeId":"e%d"}' % ordinal))
            graph.commit()
            graph.close()
            db = change.db_open(Path(tmp))
            try:
                with patch.object(change, "scope_binding", return_value="b"):
                    change.add_graph(db, Path(tmp), "p", {}, [1, "old"], "OLD")
                    change.add_graph(db, Path(tmp), "p", {}, [3, "new"], "NEW")
                change.seed_graph_delta(db, "p")
                self.assertEqual({r[0] for r in db.execute("SELECT id FROM frontier WHERE plan='p'")},
                                 {"a", "b", "c", "d"})
                self.assertFalse(db.execute("SELECT 1 FROM graph_links WHERE side='NEW' AND point='c'").fetchone())
                self.assertEqual(change.path_page(db, "p", "c")["rootChange"]["side"], "OLD")
                self.assertEqual(change.path_page(db, "p", "d")["rootChange"]["side"], "NEW")
                self.assertEqual(change.summary(db, "p")["graphChangedPoints"], 4)
            finally:
                db.close()

    def test_component_search_bounds_and_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = change.db_open(Path(tmp))
            try:
                db.executemany("INSERT INTO nodes VALUES (?,?,?)",
                               [("p", n, "{}") for n in ("a", "b", "c", "tail")])
                db.executemany("INSERT INTO edges VALUES (?,?,?,?)",
                               [("p", a, b, a+b) for a,b in
                                (("a","b"),("b","c"),("c","a"),("c","tail"))])
                first = change.component_page(db, "p", "a", limit=2)
                last = change.component_page(db, "p", "a", first["nextOffset"], limit=2)
                self.assertEqual(first["members"] + last["members"], ["a","b","c"])
                self.assertTrue(first["cyclic"])
                self.assertIsNone(last["nextOffset"])
                self.assertFalse(change.component_page(db, "p", "tail")["cyclic"])
                cut = change.component_page(db, "p", "a", visit_limit=2)
                self.assertEqual(cut["status"], "FRONTIER_LIMIT")
                self.assertEqual(cut["members"], [])
                self.assertEqual(change.component_page(db, "p", "missing")["status"], "UNRESOLVED")
            finally:
                db.close()

    def test_path_pages_preserve_alternative_predecessors_without_cycles(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = change.db_open(Path(tmp))
            try:
                db.executemany("INSERT INTO frontier VALUES (?,?,?,?,?,?,?)", [
                    ("p", "root", 0, "root", None, None, 1),
                    ("p", "a", 1, "root", "root", "ra", 1),
                    ("p", "b", 1, "root", "root", "rb", 1),
                    ("p", "end", 2, "root", "a", "ae", 1)])
                db.executemany("INSERT INTO edges VALUES (?,?,?,?)", [
                    ("p", "a", "end", "ae"), ("p", "b", "end", "be"),
                    ("p", "end", "a", "cycle")])
                first = change.path_page(db, "p", "end", limit=1)
                second = change.path_page(db, "p", "end", first["nextOffset"], limit=1)
                self.assertEqual(first["alternativeCount"], 2)
                self.assertEqual(first["alternatives"] + second["alternatives"],
                                 [dict(node="a", edge="ae"), dict(node="b", edge="be")])
                self.assertIsNone(second["nextOffset"])
                self.assertFalse(change.path_page(db, "other", "end")["reached"])
                with self.assertRaises(ValueError):
                    change.path_page(db, "p", "end", limit=101)
            finally:
                db.close()

    def test_reuse_requires_bound_dependency_and_artifact_proofs(self):
        proof = dict(complete=True, dependencyDigest="dep", artifactDigests={"rtl": "r1"},
                     evaluator="eval-1", policy="p1")
        old = dict(inputDigest="i", contextDigest="c", resultInputDigest="i", resultContextDigest="c",
                   dependencyProof=proof, resultDependencyProof=proof)
        new = dict(inputDigest="i", contextDigest="c", dependencyProof=proof)
        self.assertTrue(change.reusable_input(old, new, "p1"))
        self.assertFalse(change.reusable_input(dict(old, resultDependencyProof=None), new, "p1"))
        self.assertFalse(change.reusable_input(old, dict(new, dependencyProof=dict(proof, artifactDigests={"rtl": "r2"})), "p1"))
        self.assertFalse(change.reusable_input(old, new, "p2"))

    def test_conservative_impact_and_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / ".sael" / "coverage"
            folder.mkdir(parents=True)
            identity = sqlite3.connect(folder / "identity.sqlite3")
            identity.executescript("""
                CREATE TABLE occurrences(occurrence_id,source_id,content_hash,norm_hash,locator,context_hash,kind,text);
                CREATE TABLE lineage(from_occurrence,to_occurrence,relation,decision,supersedes);
                INSERT INTO occurrences VALUES ('a1','s1','old','old','1','ctx','TEXT','old');
                INSERT INTO occurrences VALUES ('a2','s1','new','new','1','ctx','TEXT','Reset中は禁止');
                INSERT INTO occurrences VALUES ('b1','s2','same','same','2','ctx','TEXT','same');
                INSERT INTO occurrences VALUES ('b2','s2','same','same','2','ctx','TEXT','same');
            """)
            identity.close()
            def scope(gen, ids):
                return dict(coverageScopeId="scope", projectId="project", snapshotId=f"r{gen}", profileId="p",
                    generation=gen, inventoryDigest=f"i{gen}", decompositionDigest=f"d{gen}",
                    documents=[dict(sourceId="doc", revisionId=f"r{gen}", sha256=f"h{gen}")],
                    entries=[dict(entryId=o, occurrenceId=o, elementId=s, sourceId="doc") for o, s in ids])
            old = scope(1, [("a1", "s1"), ("b1", "s2")])
            new = scope(2, [("a2", "s1"), ("b2", "s2")])
            with patch.object(change, "old_scope", return_value=old):
                def call(op, actor="author", **p):
                    return change.action(root, new, op, actor, "test", p)
                pid = call("change-build", oldGeneration=1)["planId"]
                coverage = call("change-summary", planId=pid)["changeCoverage"]
                self.assertEqual((coverage["expected"], coverage["analyzed"], coverage["approved"]), (1, 0, 0))
                self.assertEqual(call("change-coverage-page", planId=pid, kind="UNANALYZED")["items"],
                                 [dict(sourceId="s1", state="MODIFIED")])
                while call("change-step", planId=pid, limit=1)["frontier"]:
                    pass
                while not call("change-finalize", planId=pid, limit=1)["complete"]:
                    pass
                coverage = call("change-summary", planId=pid)["changeCoverage"]
                self.assertEqual((coverage["analysisRate"], coverage["approvalRate"]), (1, 0))
                self.assertFalse(call("change-coverage-page", planId=pid, kind="UNANALYZED")["items"])
                self.assertEqual(len(call("change-coverage-page", planId=pid, kind="UNAPPROVED")["items"]), 1)
                summary = call("change-summary", planId=pid)
                self.assertEqual((summary["oldSnapshot"], summary["newSnapshot"], summary["oldGeneration"]), ("r1", "r2", 1))
                self.assertIsNone(call("change-page", planId=pid)["nextOffset"])
                self.assertIsNone(call("change-impact-page", planId=pid)["nextOffset"])
                rows = call("change-impact-page", planId=pid)["items"]
                classes = {r["targetRef"]: r["classification"] for r in rows}
                self.assertEqual(classes, {"a2": "DIRECT_CHANGED", "b2": "POTENTIAL_IMPACT"})
                filtered = call("change-impact-page", planId=pid, classification="POTENTIAL_IMPACT", state="PENDING")
                self.assertEqual([r["targetRef"] for r in filtered["items"]], ["b2"])
                with self.assertRaises(ValueError):
                    call("change-impact-page", planId=pid, classification="NO_SUCH_CLASS")
                with self.assertRaises(ValueError):
                    call("change-review-preview", planId=pid)
                preview = call("change-review-preview", "reviewer", planId=pid)
                call("change-review", "reviewer", planId=pid, previewDigest=preview["previewDigest"])
                self.assertEqual(call("change-summary", planId=pid)["changeCoverage"]["approvalRate"], 1)
                self.assertFalse(call("change-coverage-page", planId=pid, kind="UNAPPROVED")["items"])
                preview = call("change-apply-preview", planId=pid)
                call("change-apply", planId=pid, previewDigest=preview["previewDigest"])
                self.assertEqual(change.completion_blockers(root, new)[0]["pending"], 2)
                manifest = call("change-requeue", planId=pid, limit=1)
                self.assertEqual(manifest["counts"]["reanalyze"], 2)
                self.assertFalse(manifest["executionReady"])
                self.assertEqual(manifest["items"][0]["kind"], "PRIMARY")
                self.assertEqual(manifest["nextOffset"], 1)
                second = call("change-requeue", planId=pid, offset=1, limit=1)
                self.assertEqual(second["manifestDigest"], manifest["manifestDigest"])
                self.assertNotEqual(second["items"][0]["targetRef"], manifest["items"][0]["targetRef"])
                evidence = dict(id="EV-1", occurrenceId="a2", start=0, quote="Reset", contentHash="new")
                with patch("combination_workbench.bound_evidence", side_effect=lambda root, scope, items: {e["id"]: e for e in items}):
                    p = call("change-resolution-preview", planId=pid, targetRef="a2", decision="REANALYZED", evidence=[evidence])
                    saved = call("change-resolution-save", planId=pid, targetRef="a2", decision="REANALYZED",
                                 evidence=[evidence], previewDigest=p["previewDigest"])
                    listed = call("change-resolution-page", planId=pid, targetRef="a2")["items"]
                    self.assertEqual(listed[0]["resolution"]["evidenceDetails"], [evidence])
                    with self.assertRaises(ValueError):
                        call("change-resolution-review-preview", planId=pid, targetRef="a2", resolutionId=saved["resolutionId"])
                    p = call("change-resolution-review-preview", "reviewer", planId=pid, targetRef="a2", resolutionId=saved["resolutionId"])
                    call("change-resolution-review", "reviewer", planId=pid, targetRef="a2", resolutionId=saved["resolutionId"],
                         previewDigest=p["previewDigest"])
                self.assertEqual(change.completion_blockers(root, new)[0]["pending"], 1)
                self.assertNotEqual(call("change-requeue", planId=pid)["manifestDigest"], manifest["manifestDigest"])


if __name__ == "__main__":
    unittest.main()
