import unittest

from negative_decision import coverage


class NegativeCoverageIntegrityTest(unittest.TestCase):
    def test_review_generator_is_counted_once(self):
        result = coverage(3, ["NO_REQUIREMENT", "NOT_APPLICABLE"], iter(["APPROVED", "REJECTED"]))
        self.assertEqual(result["negativeReviewRate"], 100)
        self.assertEqual(result["negativeRejectionRate"], 50)

    def test_impossible_counts_do_not_show_completion(self):
        for expected, dispositions, reviews in ((0, ["EXTRACTED"], []),
                                                (1, ["NO_REQUIREMENT"], ["APPROVED", "APPROVED"])):
            with self.assertRaises(ValueError):
                coverage(expected, dispositions, reviews)
        with self.assertRaises(ValueError):
            coverage(1, {"NO_REQUIREMENT": -1}, {})
