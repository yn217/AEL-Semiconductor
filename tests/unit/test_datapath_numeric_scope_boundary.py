import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import datapath_numeric_model as model


class NumericScopeBoundaryTests(unittest.TestCase):
    def test_admission_rejects_non_records(self):
        kept, rejected = model.admit([None, "not a record"], "S", "P")
        self.assertEqual(kept, [])
        self.assertEqual(len(rejected), 2)
        self.assertTrue(all(r["errors"] for r in rejected))

    def test_malformed_scopes_are_reported_without_hashing_untrusted_values(self):
        for scope in (dict(snapshotId=[], profileId="P"), dict(snapshotId="S", profileId={}),
                      dict(snapshotId=None, profileId="P")):
            with self.subTest(scope=scope):
                errors = model.check_references([dict(id="F", **scope)])
                self.assertTrue(any("invalid snapshot/profile scope" in e for e in errors))

    def test_valid_distinct_scopes_still_report_mixing(self):
        errors = model.check_references([dict(id="F", snapshotId="S", profileId="P"),
                                         dict(id="G", snapshotId="S", profileId="Q")])
        self.assertTrue(any("mix" in e for e in errors))
