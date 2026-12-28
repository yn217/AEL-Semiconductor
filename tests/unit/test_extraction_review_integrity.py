import unittest

from extraction_review import tally, validate_result


class ExtractionReviewIntegrityTest(unittest.TestCase):
    def test_duplicate_results_cannot_complete_an_obligation(self):
        ob = dict(reviewObligationId="O", exemptReason=None)
        result = dict(reviewObligationId="O", result="NO_FINDING")
        counts = tally([ob], [result, result], {})
        self.assertEqual((counts["accepted"], counts["unprocessed"]), (0, 1))

    def test_missing_digest_and_malformed_findings_are_rejected(self):
        ob = dict(reviewObligationId="O", mode="BLIND_REVIEW", occurrenceId="S", reviewPerspectiveId="P")
        result = dict(ob, result="FINDING", findings=[None])
        errors = validate_result(result, {"O": ob}, {}, set())
        self.assertIn("stale or unknown inputDigest", errors)
        self.assertIn("invalid finding", errors)
