from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import spec_completeness as sc

BASE = dict(id="S1", snapshotId="snap1", profileId="p", catalogDigest="c1", partitionDigest="p1",
            ruleSetDigest="r1", bounds={"depth": 2}, approvalState="approved")


def scope(dims, **over):
    return sc.make_scope({**BASE, **over}, dims)


class SpecCompletenessTest(unittest.TestCase):
    def test_d01_excluded_removed_from_denominator(self):
        s = scope({"source": {"expectedCount": "100", "enumeratedCount": 100, "excludedCount": 10,
                              "evaluatedCount": 60}})
        r = sc.rates(s, "source")
        self.assertEqual((r["evaluation"]["numerator"], r["evaluation"]["denominator"]), (60, 90))
        self.assertEqual(r["enumeration"]["denominator"], 100)

    def test_d02_unapproved_exclusion_stays_in_denominator(self):
        s = scope({"source": {"expectedCount": "100", "evaluatedCount": 60}})
        self.assertEqual(sc.rates(s, "source")["evaluation"]["denominator"], 100)

    def test_d03_zero_and_unknown_have_no_rate(self):
        s = scope({"source": {"expectedCount": "0"}, "condition": {"expectedCount": None, "unknownCount": 5}})
        self.assertIsNone(sc.rates(s, "source")["evaluation"]["rate"])
        r = sc.rates(s, "condition")["evaluation"]
        self.assertIsNone(r["rate"])
        self.assertTrue(r["reason"])

    def test_unprovided_dimension_is_not_zero_filled(self):
        r = sc.rates(scope({}), "observation")
        self.assertIsNone(r["evaluation"]["rate"])
        self.assertEqual(r["evaluation"]["reason"], "dimension not provided")

    def test_unknown_blocked_failed_not_counted_as_evaluated(self):
        s = scope({"operation": {"expectedCount": "10", "evaluatedCount": 4, "unknownCount": 2,
                                 "blockedCount": 2, "failedCount": 2}})
        self.assertEqual(sc.rates(s, "operation")["evaluation"]["rate"], 0.4)

    def test_unapproved_scope_flagged(self):
        s = scope({"source": {"expectedCount": "4"}}, approvalState="draft")
        self.assertFalse(sc.rates(s, "source")["denominatorApproved"])

    def test_d06_no_mixing_across_scopes(self):
        d = {"source": {"expectedCount": "5", "enumeratedCount": 5}}
        a, b = scope(d), scope(d)
        self.assertEqual(sc.combine([a, b], "source")["expectedCount"], "10")
        for over in ({"snapshotId": "snap2"}, {"profileId": "q"}, {"catalogDigest": "x"},
                     {"partitionDigest": "x"}, {"ruleSetDigest": "x"}, {"bounds": {"depth": 3}}, {"id": "S2"}):
            with self.assertRaises(ValueError):
                sc.combine([a, scope(d, **over)], "source")

    def test_combine_rejects_unknown_denominator(self):
        a = scope({"source": {"expectedCount": None}})
        with self.assertRaises(ValueError):
            sc.combine([a, a], "source")

    def test_invalid_inputs_rejected(self):
        bad_dims = [{"source": {"expectedCount": 5}}, {"source": {"expectedCount": "05"}},
                    {"source": {"expectedCount": "-1"}}, {"source": {"expectedCount": "1", "evaluatedCount": -1}},
                    {"source": {"expectedCount": "1", "evaluatedCount": True}},
                    {"source": {"expectedCount": "5", "excludedCount": 6}},
                    {"source": {"expectedCount": "5", "evaluatedCount": 6}},
                    {"source": {"expectedCount": "5", "bogusCount": 1}}, {"source": {}},
                    {"nope": {"expectedCount": "1"}}]
        for dims in bad_dims:
            with self.assertRaises(ValueError, msg=dims):
                scope(dims)
        for over in ({"id": ""}, {"bounds": "x"}):
            with self.assertRaises(ValueError):
                scope({}, **over)
        with self.assertRaises(ValueError):
            sc.make_scope({"id": "S"}, {})

    def test_all_nine_dimensions_have_units(self):
        self.assertEqual(set(sc.UNITS), set(sc.DIMENSIONS))
        self.assertEqual(len(sc.DIMENSIONS), 9)


if __name__ == "__main__":
    unittest.main()
