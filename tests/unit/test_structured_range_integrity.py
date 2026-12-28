import unittest

from unit.test_ai_structured_output import manifest, rec
from ai_structured_output import Reject, check_obligation


class StructuredRangeIntegrityTest(unittest.TestCase):
    def test_partial_range_must_belong_to_current_occurrence(self):
        for occurrence, locator in (("OTHER", "LOC-001"), ("OCC-001", "UNKNOWN")):
            item = rec(1, disposition="PARTIAL", unprocessedRanges=[
                dict(occurrenceId=occurrence, locatorRef=locator, reason="unprocessed")])
            with self.assertRaises(Reject) as error:
                check_obligation(item, manifest())
            self.assertEqual(error.exception.code, "UNPROCESSED_RANGE_OUT_OF_SCOPE")

    def test_extracted_cannot_claim_unprocessed_range(self):
        item = rec(1, unprocessedRanges=[dict(occurrenceId="OCC-001", locatorRef="LOC-001", reason="partial")])
        with self.assertRaises(Reject) as error:
            check_obligation(item, manifest())
        self.assertEqual(error.exception.code, "EXTRACTED_WITH_UNPROCESSED_RANGES")
