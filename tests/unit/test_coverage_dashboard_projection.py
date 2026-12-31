import tempfile
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import coverage_dashboard as dashboard
import coverage_workbench as coverage
from reference_workbench import scope_binding


class DashboardTest(unittest.TestCase):
    def test_detail_views_keep_original_denominator_and_distinguish_exclusions(self):
        scope = dict(coverageScopeId="scope", snapshotId="snap", profileId="profile", generation=1,
                     documents=[dict(sourceId="doc")])
        binding = scope_binding(scope)
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / ".sael" / "coverage").mkdir(parents=True)
            db = coverage.open_db(root)
            db.execute("INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (binding, "metric", "COV-004", "PROCESSED", "{}", "token", "PROVISIONAL",
                        "PUBLISHED", 4, "4", "[]", "{}", 1))
            for i, (processed, approved, excluded) in enumerate(
                    [(1, 1, 0), (1, 0, 0), (0, 0, 1), (0, 0, 0)]):
                db.execute("INSERT INTO members VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (binding, "metric", str(i), i, processed, 0, approved, 0, 0, excluded, "[]", "{}", 0, 0))
                db.execute("INSERT INTO groups VALUES (?,?,?,?)", (binding, "metric", "doc", str(i)))
                if i < 2:
                    db.execute("INSERT INTO groups VALUES (?,?,?,?)", (binding, "metric", "subset", str(i)))
                db.execute("UPDATE members SET states=? WHERE binding=? AND snapshot=? AND id=?",
                           (json.dumps({"execution": ["PASS", "FAIL", "NOT_RUN", "NOT_RUN"][i],
                                        "semantic": "UNKNOWN" if i == 3 else "DEFINED",
                                        **({"review": "unrecorded"} if i == 0 else {})}),
                            binding, "metric", str(i)))
            db.close()
            with patch.object(dashboard, "describe", return_value=({"token": "token"}, None)):
                remaining = dashboard.page(root, scope, "metric", "remaining", document="doc")
                self.assertEqual([r["id"] for r in remaining["items"]], ["1", "3"])
                self.assertEqual((remaining["denominator"], remaining["remaining"], remaining["filteredCount"]), (4, 2, 2))
                self.assertEqual(remaining["wholeDenominator"], 4)
                subset = dashboard.page(root, scope, "metric", "remaining", group="subset")
                self.assertEqual((subset["wholeDenominator"], subset["denominator"], subset["filteredCount"]), (4, 2, 1))
                self.assertEqual(subset["whole"]["denominator"], 4)
                self.assertGreaterEqual(subset["whole"]["filteredCount"], subset["filteredCount"])
                self.assertGreaterEqual(subset["whole"]["numerator"], subset["numerator"])
                self.assertEqual([r["id"] for r in dashboard.page(root, scope, "metric", "unmet")["items"]], ["2", "3"])
                self.assertEqual([r["id"] for r in dashboard.page(root, scope, "metric", "unprocessed")["items"]], ["2", "3"])
                self.assertEqual(dashboard.page(root, scope, "metric", "denominator")["filteredCount"], 4)
                self.assertEqual(remaining["stateCounts"]["execution"], {"FAIL": 1, "NOT_RUN": 2, "PASS": 1, "unrecorded": 0})
                self.assertEqual(remaining["stateCounts"]["review"]["unrecorded"], 4)
                self.assertEqual([r["id"] for r in dashboard.page(root, scope, "metric", "failed")["items"]], ["1"])
                self.assertEqual(dashboard.page(root, scope, "metric", "notRun")["filteredCount"], 2)
                filtered = dashboard.page(root, scope, "metric", "dimension", document="doc",
                                          dimension="execution", value="NOT_RUN", limit=1)
                self.assertEqual((filtered["denominator"], filtered["filteredCount"], filtered["nextOffset"]), (4, 2, 1))
                self.assertEqual(filtered["items"][0]["id"], "2")
                missing = dashboard.page(root, scope, "metric", "dimension", dimension="review", value="unrecorded")
                self.assertEqual(missing["filteredCount"], 4)
                with self.assertRaises(ValueError):
                    dashboard.page(root, scope, "metric", "dimension", dimension="invalid", value="PASS")
                with self.assertRaises(ValueError):
                    dashboard.page(root, scope, "metric", "invalid")

    def test_scoped_projection_and_paging(self):
        scope = dict(coverageScopeId="scope", snapshotId="snap", profileId="profile", generation=1,
                     documents=[dict(sourceId="doc")], denominatorState="PROVISIONAL")
        binding = scope_binding(scope)
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / ".sael" / "coverage").mkdir(parents=True)
            db = coverage.open_db(root)
            db.execute("INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (binding, "metric", "COV-004", "PROCESSED", "{}", "token", "PROVISIONAL",
                        "PUBLISHED", 2, "2", "[]", '{"numerator":1,"denominator":2}', 1))
            for i in range(2):
                mid = str(i)
                db.execute("INSERT INTO members VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (binding, "metric", mid, i, i, 0, 0, 0, 0, 0, "[]", "{}", 0, 0))
                db.executemany("INSERT INTO groups VALUES (?,?,?,?)",
                               [(binding, "metric", "doc", mid), (binding, "metric", "perspective", mid)])
            db.close()
            with patch.object(dashboard, "describe", return_value=({"token": "token"}, None)):
                self.assertEqual(len(dashboard.overview(root, scope)["cards"]), 24)
                matrix = dashboard.matrix(root, scope, "metric")
                self.assertEqual(matrix["items"][0]["numerator"], 1)
                first = dashboard.page(root, scope, "metric", "denominator", limit=1,
                                       group="perspective", document="doc")
                self.assertEqual(first["nextOffset"], 1)
                self.assertEqual(dashboard.page(root, scope, "metric")["items"][0]["id"], "0")
            with patch.object(dashboard, "describe", return_value=({"token": "new"}, None)):
                self.assertFalse(dashboard.page(root, scope, "metric")["fresh"])
            self.assertFalse(dashboard.gates(root, scope)["available"])
