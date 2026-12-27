from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from sael.analysis.change_impact import ImpactRows


class RetestSnapshotCacheTest(TestCase):
    def test_different_snapshots_do_not_share_retest_results(self):
        rows = ImpactRows([])
        first = SimpleNamespace(project_id="p", profile="a", snapshot_id="v1")
        second = SimpleNamespace(project_id="p", profile="a", snapshot_id="v2")
        with patch("sael.analysis.change_impact.retest_preview", side_effect=["one", "two"]) as preview:
            self.assertEqual(rows.retest(first), "one")
            self.assertEqual(rows.retest(first), "one")
            self.assertEqual(rows.retest(second), "two")
            self.assertEqual(preview.call_count, 2)
