import csv
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import coverage_resolution as resolution
import coverage_workbench as ledger
from reference_workbench import scope_binding


class CoverageResolutionTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / ".sael" / "coverage").mkdir(parents=True)
        self.scope = dict(coverageScopeId="S", snapshotId="s2", profileId="p", projectId="project", generation=2,
                          documents=[dict(sourceId="doc")])
        self.binding = scope_binding(self.scope)
        db = ledger.open_db(self.root)
        for binding in (self.binding, "old"):
            db.execute("INSERT INTO bindings VALUES (?,?,?,?,?)", (binding, "S", "p", "project", binding))
            db.execute("INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (binding, "metric", "COV-004", "PROCESSED", "{}", "token", "PROVISIONAL", "PUBLISHED",
                        3, "3", "[]", '{"expectedSetDigest":"digest"}', 1))
        for binding, entries in ((self.binding, [("A", 1, 1, 0), ("B", 0, 0, 0), ("C", 1, 1, 1)]),
                                 ("old", [("A", 0, 0, 0), ("B", 0, 0, 0), ("D", 1, 1, 0)])):
            for i, (mid, processed, approved, excluded) in enumerate(entries):
                db.execute("INSERT INTO members VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (binding, "metric", mid, i, processed, 0, approved, 0, 0, excluded, '["ref"]',
                     json.dumps(dict(processing="COMPLETE" if processed else "UNKNOWN")), 0, 0))
                db.execute("INSERT INTO groups VALUES (?,?,?,?)", (binding, "metric", "doc", mid))
        db.close()

    @patch("coverage_dashboard.selected")
    def test_transition_cell_separates_declaration_and_observation(self, selected):
        import sqlite3
        import ai_task_planner as planner
        from sequence_workbench import GENERATOR
        dg = "spec"
        run = planner.digest([self.binding, dg, GENERATOR])
        selected.return_value = (dict(status="PUBLISHED", family="COV-018",
            selection=dict(runId=run, specDigest=dg, dimension="state")), True)
        db = ledger.open_db(self.root)
        db.execute("INSERT INTO members VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (self.binding, "cell-metric", "idle", 0, 0, 0, 0, 0, 0, 0, json.dumps([run]), "{}", 0, 0))
        db.close()
        db = sqlite3.connect(self.root / ".sael/coverage/sequences.sqlite3")
        db.executescript("CREATE TABLE specs(binding,digest,body); CREATE TABLE coverage_items(binding,run,kind,id);")
        db.execute("INSERT INTO specs VALUES (?,?,?)", (self.binding, dg, json.dumps(dict(policy=dict(states=["idle"])))))
        db.commit()
        db.close()
        result = resolution.generated_cell(self.root, self.scope, "cell-metric", "idle")
        self.assertEqual(result["status"], "NOT_OBSERVED")
        self.assertFalse(result["cell"]["observed"])

    @patch("coverage_dashboard.selected")
    def test_generated_cell_is_scoped_to_exact_target(self, selected):
        import sqlite3
        import ai_task_planner as planner
        run, target = "run", "read"
        mid = planner.digest([run, 3, target])
        selected.return_value = (dict(status="PUBLISHED", family="COV-015", selection=dict(runId=run)), True)
        db = ledger.open_db(self.root)
        db.execute("INSERT INTO members VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (self.binding, "cell-metric", mid, 0, 0, 0, 0, 0, 0, 0, json.dumps([run, "3"]), "{}", 0, 0))
        db.close()
        db = sqlite3.connect(self.root / ".sael/coverage/combinations.sqlite3")
        db.executescript("CREATE TABLE runs(binding,id,spec); CREATE TABLE specs(binding,digest,body);"
                         "CREATE TABLE outputs(binding,run,ordinal,targetIndex,body);")
        db.execute("INSERT INTO runs VALUES (?,?,?)", (self.binding, run, "spec"))
        db.execute("INSERT INTO specs VALUES (?,?,?)", (self.binding, "spec", json.dumps(dict(targets=[target]))))
        db.execute("INSERT INTO outputs VALUES (?,?,?,?,?)", (self.binding, run, "3", 0, '{"definitionState":"DEFINED"}'))
        db.commit()
        db.close()
        result = resolution.generated_cell(self.root, self.scope, "cell-metric", mid)
        self.assertEqual((result["target"], result["cell"]["definitionState"]), (target, "DEFINED"))
        selected.return_value = (selected.return_value[0], False)
        with self.assertRaisesRegex(ValueError, "Current"):
            resolution.generated_cell(self.root, self.scope, "cell-metric", mid)

    @patch("coverage_dashboard.selected")
    def test_selection_resolves_only_eligible_members(self, selected):
        selected.return_value = (dict(axis="PROCESSED", state="PROVISIONAL", status="PUBLISHED"), True)
        result = resolution.selection_page(self.root, self.scope, "metric", view="all", group="doc")
        self.assertEqual((result["ids"], result["total"], result["nextOffset"]), (["B"], 1, None))
        self.assertEqual(result["execution"], "NOT_STARTED")
        selected.return_value = (selected.return_value[0], False)
        with self.assertRaisesRegex(ValueError, "Refresh"):
            resolution.selection_page(self.root, self.scope, "metric")

    @patch("coverage_dashboard.selected")
    def test_residual_and_preview(self, selected):
        selected.return_value = (dict(axis="PROCESSED", family="COV-004", state="PROVISIONAL", status="PUBLISHED", blockers=[]), True)
        result = resolution.residual_page(self.root, self.scope, "metric", limit=1)
        self.assertEqual((result["originalDenominator"], result["remaining"], result["approvalExclusionOverlap"]), (3, 1, 1))
        self.assertEqual(result["items"][0]["id"], "B")
        plan = resolution.preview(self.root, self.scope, "metric", ["B", "B", "C"])
        self.assertEqual([x["id"] for x in plan["targets"]], ["B"])
        self.assertEqual(plan["skipped"], [dict(id="C", reason="excluded")])
        self.assertEqual(plan["duplicateSelections"], 1)
        selected.return_value = (selected.return_value[0], False)
        with self.assertRaisesRegex(ValueError, "Refresh"):
            resolution.preview(self.root, self.scope, "metric", ["B"])

    def test_compare_and_scope_boundary(self):
        result = resolution.compare(self.root, self.scope, "old", "metric", self.binding, "metric", limit=2)
        self.assertEqual(result["counts"], dict(added=1, removed=1, record_changed=1, unchanged=1))
        self.assertEqual(result["nextOffset"], 2)
        self.assertEqual(result["items"][0]["id"], "A")
        with self.assertRaisesRegex(ValueError, "scope"):
            resolution.compare(self.root, self.scope, "other", "metric", self.binding, "metric")
        self.assertEqual(len(resolution.history(self.root, self.scope)), 2)

    @patch("coverage_dashboard.selected")
    def test_group_union_does_not_average_or_double_count(self, selected):
        selected.return_value = (dict(axis="PROCESSED", family="COV-004", state="PROVISIONAL", status="PUBLISHED", blockers=[]), True)
        db = ledger.open_db(self.root)
        db.executemany("INSERT INTO groups VALUES (?,?,?,?)", [(self.binding, "metric", "child1", "A"),
            (self.binding, "metric", "child1", "B"), (self.binding, "metric", "child2", "A")])
        db.close()
        data = resolution.groups(self.root, self.scope, "metric", group_ids=["child1", "child2", "child1"])
        self.assertEqual(data["union"]["members"], 2)
        self.assertEqual(data["union"]["met"], 1)
        self.assertEqual(resolution.groups(self.root, self.scope, "metric", group_ids=[])["union"]["members"], 0)

    @patch("coverage_dashboard.selected")
    def test_csv_keeps_scope_and_escapes_formulas(self, selected):
        selected.return_value = (dict(axis="PROCESSED", family="COV-004", state="PROVISIONAL", status="PUBLISHED", blockers=[]), True)
        db = ledger.open_db(self.root)
        db.execute("UPDATE members SET id='=1+1' WHERE binding=? AND snapshot='metric' AND id='B'", (self.binding,))
        db.close()
        rows = list(csv.DictReader(io.StringIO("".join(resolution.csv_export(self.root, self.scope, "metric")))))
        self.assertEqual((rows[0]["recordType"], rows[0]["originalDenominator"]), ("scope", "3"))
        self.assertEqual(rows[1]["memberId"], "'=1+1")


if __name__ == "__main__":
    unittest.main()
