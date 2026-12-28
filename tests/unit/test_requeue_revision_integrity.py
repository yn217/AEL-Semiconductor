import unittest

from requeue_scheduler import RequeueLedger


class RequeueRevisionIntegrityTest(unittest.TestCase):
    def test_new_revision_does_not_credit_old_results(self):
        ledger = RequeueLedger("S", "R1", ["A", "B"], valid=["A"], approved=["A"], not_applicable=["B"])
        self.assertTrue(ledger.stats()["complete"])
        ledger.mark_revision("R2")
        self.assertEqual(ledger.remaining()["processing"], ["A", "B"])
        self.assertFalse(ledger.stats()["complete"])
        self.assertEqual(ledger.audit[-1]["invalidated"], ["A", "B"])

    def test_empty_scope_does_not_report_completion(self):
        stats = RequeueLedger("S", "R", []).stats()
        self.assertIsNone(stats["coverage"])
        self.assertFalse(stats["complete"])
