import unittest

from sael.core.gui_migration_ledger import summarize


class MigrationDeprecationTest(unittest.TestCase):
    def test_deprecated_still_needs_verification(self):
        record = dict(legacyId="L1", sourcePath="viewer", legacyBehavior="open", mappingKind="LEGACY_ONLY",
                      migrationStrategy="deprecation-candidate", risk="low", owner="owner", status="DEPRECATED",
                      evidenceDigest="a" * 64, deprecation=dict(alternativePath="new", usageImpact="none",
                      dataCompatibility="unchanged", notification="documented", rollback="restore",
                      approval=dict(reviewerId="reviewer", provenance="human_approval", reviewerType="human",
                                    result="approved", legacyId="L1",
                                    evidenceDigest="a" * 64)))
        result = summarize([record], ["L1"])
        self.assertFalse(result["complete"])
        self.assertEqual(result["unverified"], ["L1"])
        self.assertTrue(summarize([dict(record, status="REMOVED")], ["L1"])["complete"])


if __name__ == "__main__":
    unittest.main()
