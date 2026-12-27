import csv
import io
import json
from pathlib import Path
import unittest

import model_loader
from sael.review import review_export
from sael.review.fixed_export_reconciliation import check_fixed_export

ROOT = Path(__file__).resolve().parents[2]


class FixedExportReconciliationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        model = model_loader.load(ROOT / 'examples/sync_fifo')
        cls.data = review_export.pack(model, ['REQ-FIFO-003-A'])
        cls.json_text = review_export.render(cls.data, 'json')
        cls.csv_text = review_export.render(cls.data, 'csv')

    def test_fixed_scope_and_distinct_status(self):
        result = check_fixed_export(self.json_text, self.csv_text)
        self.assertTrue(result['match'], result)
        self.assertEqual(result['scope']['requirementRevisions'], {'REQ-FIFO-003-A': 1})
        self.assertEqual(result['exportStatus'], 'generated')
        self.assertEqual(result['approvalStatus'], 'not_approved_by_export')
        self.assertTrue(self.data['unresolved'])

    def test_missing_unresolved_and_duplicate_rows(self):
        rows = list(csv.reader(io.StringIO(self.csv_text)))
        idx = rows[0].index('recordType')
        missing = [r for r in rows if r[idx] != 'unresolved']
        out = io.StringIO(newline='')
        csv.writer(out).writerows(missing)
        result = check_fixed_export(self.json_text, out.getvalue())
        self.assertFalse(result['match'])
        self.assertIn('unresolved', result['differences'])
        out = io.StringIO(newline='')
        csv.writer(out).writerows(rows + [rows[1]])
        result = check_fixed_export(self.json_text, out.getvalue())
        self.assertFalse(result['match'])
        self.assertIn('duplicates', result['differences'])

    def test_changed_revision_or_snapshot_rejected(self):
        rows = list(csv.reader(io.StringIO(self.csv_text)))
        rows[1][rows[0].index('revision')] = 'stale'
        rows[1][rows[0].index('snapshotId')] = 'other-snapshot'
        out = io.StringIO(newline='')
        csv.writer(out).writerows(rows)
        result = check_fixed_export(self.json_text, out.getvalue())
        self.assertFalse(result['match'])
        self.assertIn('revision', result['differences'])
        self.assertIn('version', result['differences'])
