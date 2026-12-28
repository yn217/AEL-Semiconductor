import unittest

from sael.verification.verification_discovery_ledger import (
    LedgerError, inventory_disposition_report, source_disposition,
)


class InventoryDispositionTests(unittest.TestCase):
    def test_review_and_unavailable_source_are_independent(self):
        inventory = dict(snapshotId="S", profileId="P", units=[
            dict(id="U1", kind="paragraph"), dict(id="U2", kind="placeholder")])
        dispositions = [source_disposition("U1", "normative", ["R"], reviewRef="review"),
                        source_disposition("U2", "informative", reviewRef="review2")]
        report = inventory_disposition_report(inventory, dispositions, snapshot_id="S", profile_id="P")
        self.assertEqual(report["blocked"], ["U2"])
        self.assertFalse(report["complete"])
        inventory["units"].pop()
        report = inventory_disposition_report(inventory, dispositions[:1], snapshot_id="S", profile_id="P",
                                              verified_review_refs={"review"})
        self.assertTrue(report["complete"])
        dispositions[0]["reviewRef"] = None
        self.assertEqual(inventory_disposition_report(inventory, dispositions[:1], snapshot_id="S",
                                                      profile_id="P")["unreviewed"], ["U1"])

    def test_stale_duplicate_and_out_of_scope_are_rejected(self):
        inventory = dict(snapshotId="S", profileId="P", units=[dict(id="U")])
        d = source_disposition("U", "normative", ["R"])
        for rows, snapshot in (([d], "old"), ([d, d], "S"),
                               ([source_disposition("other", "informative")], "S")):
            with self.assertRaises(LedgerError):
                inventory_disposition_report(inventory, rows, snapshot_id=snapshot, profile_id="P")
