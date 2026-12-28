import unittest

from sael.analysis import spec_completeness as sc


SCOPE = dict(id="S", snapshotId="snap", profileId="P", catalogDigest="cat",
             partitionDigest="part", ruleSetDigest="rules", bounds={"depth": 2}, approvalState="approved")


def target(key, evaluation="queued", review="pending", exclusion="none", scope=None):
    return dict(key=key, scope=scope or SCOPE, evaluationState=evaluation,
                reviewState=review, exclusionState=exclusion)


class DenominatorTests(unittest.TestCase):
    def test_units_and_unique_targets_keep_unapproved_exclusions(self):
        self.assertEqual(set(sc.UNITS), set(sc.DIMENSIONS))
        rows = [target("A", "evaluated", "reviewed"), target("B", exclusion="approved"),
                target("C", exclusion="candidate"), target("D", "unknown"),
                target("E", "blocked"), target("F", "failed")]
        counts = sc.dimension_from_targets(SCOPE, "10", rows + [rows[0]])
        self.assertEqual(counts["enumeratedCount"], 6)
        self.assertEqual(counts["excludedCount"], 1)
        self.assertEqual(counts["evaluatedCount"], 1)
        self.assertEqual(counts["reviewedCount"], 1)
        self.assertEqual([counts[k] for k in ("unknownCount", "blockedCount", "failedCount")], [1, 1, 1])
        scope = sc.make_scope(SCOPE, {"source": counts})
        self.assertEqual(sc.rates(scope, "source")["evaluation"]["denominator"], 9)

    def test_unknown_zero_and_invalid_counts(self):
        self.assertIsNone(sc.rates(sc.make_scope(SCOPE, {
            "condition": sc.dimension_from_targets(SCOPE, None, [])}), "condition")["evaluation"]["rate"])
        self.assertIsNone(sc.rates(sc.make_scope(SCOPE, {
            "source": sc.dimension_from_targets(SCOPE, "0", [])}), "source")["evaluation"]["rate"])
        for row in (dict(expectedCount="3", evaluatedCount=2, enumeratedCount=1),
                    dict(expectedCount="3", reviewedCount=2, evaluatedCount=1),
                    dict(expectedCount="3", evaluatedCount=2, failedCount=2)):
            with self.assertRaises(ValueError):
                sc.make_dimension(row)
        with self.assertRaises(ValueError):
            sc.dimension_from_targets(SCOPE, "0", [target("A")])
        with self.assertRaises(ValueError):
            sc.dimension_from_targets(SCOPE, "2", [target("A"), target("A", "failed")])
        with self.assertRaises(ValueError):
            sc.dimension_from_targets(SCOPE, "2", [target("A", "unknown", "reviewed")])

    def test_scope_identity_includes_version_profile_bounds_and_approval(self):
        for change in (dict(snapshotId="other"), dict(profileId="Q"), dict(catalogDigest="x"),
                       dict(partitionDigest="x"), dict(ruleSetDigest="x"), dict(bounds={"depth": 3}),
                       dict(approvalState="draft")):
            other = dict(SCOPE, **change)
            with self.assertRaises(ValueError):
                sc.dimension_from_targets(SCOPE, "2", [target("A", scope=other)])
            with self.assertRaises(ValueError):
                sc.combine_scopes([sc.make_scope(SCOPE, {"source": {"expectedCount": "1"}}),
                                   sc.make_scope(other, {"source": {"expectedCount": "1"}})], "source")


if __name__ == "__main__":
    unittest.main()
