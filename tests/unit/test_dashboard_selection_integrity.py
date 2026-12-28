import tempfile
import unittest
from pathlib import Path

import coverage_dashboard as dashboard
import coverage_workbench as coverage
from reference_workbench import scope_binding


class DashboardSelectionIntegrityTest(unittest.TestCase):
    def test_overview_keeps_distinct_selections_for_same_axis(self):
        scope = dict(coverageScopeId="scope", snapshotId="snap", profileId="profile", generation=1,
                     documents=[dict(sourceId="doc")])
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / ".sael" / "coverage").mkdir(parents=True)
            db = coverage.open_db(root)
            for sid, selection in (("a", '{"ip":"FIFO"}'), ("b", '{"ip":"DMA"}')):
                db.execute("INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (scope_binding(scope), sid, "COV-004", "PROCESSED", selection, "token",
                            "FIXED", "PUBLISHED", 1, "1", "[]", "{}", 1))
            db.close()
            card = next(c for c in dashboard.overview(root, scope)["cards"] if c["family"] == "COV-004")
            self.assertEqual({x["snapshotId"] for x in card["snapshots"]}, {"a", "b"})
