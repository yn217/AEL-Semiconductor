import unittest

from coverage_metrics import check_exclusions, rollup


class CoverageMetricIntegrityTest(unittest.TestCase):
    def test_exclusions_require_unique_expected_ids(self):
        exclusion = dict(id="A", reason="not_applicable", sourceRef="S", rule="R", revision="1", approver="H")
        with self.assertRaises(ValueError):
            check_exclusions([exclusion], ["B"])
        with self.assertRaises(ValueError):
            check_exclusions([exclusion, exclusion], ["A"])

    def test_superseded_group_cannot_contribute_to_current_rollup(self):
        group = dict(scope="S", policyRevision="P", expected=["A"], valid=["A"], state="SUPERSEDED")
        with self.assertRaises(ValueError):
            rollup({"G": group}, {})
