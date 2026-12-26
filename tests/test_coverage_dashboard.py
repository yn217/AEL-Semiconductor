import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import coverage_dashboard as dashboard
import coverage_workbench as coverage
from reference_workbench import scope_binding


class DashboardTest(unittest.TestCase):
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
