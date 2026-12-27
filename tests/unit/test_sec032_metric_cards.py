from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sec032_metric_cards import GROUPS, METRIC_IDS, build_dashboard, metric_card, union_rollup


def card(exp, done, state="FIXED", mid="COV-004", snap="S1", **kw):
    return metric_card(mid, "SOC", "COV-1", exp, done, state, snapshot_id=snap, **kw)


class T(unittest.TestCase):
    def test_24_metrics_6_groups(self):
        self.assertEqual((len(METRIC_IDS), len(GROUPS), len(set(METRIC_IDS))), (24, 6, 24))

    def test_example_ratio_and_remaining(self):
        c = card(range(252600), range(220000), "PROVISIONAL")
        self.assertEqual((c["remainingCount"], c["display"]), (32600, "87.09% (PROVISIONAL)"))
        self.assertFalse(c["complete"])

    def test_zero_and_unknown_denominator(self):
        z = card([], [])
        self.assertIsNone(z["ratio"])
        self.assertEqual(z["display"], "N/A")
        self.assertFalse(z["complete"])
        u = card(range(5), range(5), "UNKNOWN")
        self.assertIsNone(u["ratio"])
        self.assertEqual(u["display"], "UNKNOWN")
        self.assertFalse(u["complete"])

    def test_rounding_never_shows_100(self):
        c = card(range(100000), range(99999))
        self.assertEqual(c["display"], "99.99%")
        self.assertFalse(c["complete"])

    def test_provisional_100_not_complete_and_blockers(self):
        self.assertFalse(card(range(3), range(3), "PROVISIONAL")["complete"])
        self.assertFalse(card(range(3), range(3), upstream_blockers=["UNPARSED-PAGES"])["complete"])
        self.assertTrue(card(range(3), range(3))["complete"])

    def test_exclusions_and_done_outside_expected(self):
        c = card(["a", "b", "c"], ["a", "x"], approved_exclusions=["c"])
        self.assertEqual((c["numerator"], c["denominator"], c["approvedExclusionCount"], c["remainingRefs"]),
                         (1, 2, 1, ["b"]))

    def test_shared_ids_union_not_double_counted(self):
        e, d, _ = union_rollup([dict(expected=["r1", "r2"], done=["r1"]),
                                dict(expected=["r2", "r3"], done=["r2"])])
        c = card(e, d)
        self.assertEqual((c["numerator"], c["denominator"]), (2, 3))

    def test_rollup_exclusion_requires_all_scopes(self):
        e, d, x = union_rollup([dict(expected=["a", "b"], done=["outside"], exclusions=["a", "b"]),
                                dict(expected=["a"], done=[], exclusions=[])])
        self.assertEqual((e, d, x), ({"a", "b"}, set(), {"b"}))

    def test_snapshot_mix_rejected_and_invalid(self):
        with self.assertRaises(ValueError):
            build_dashboard("S1", [card([1], [1]), card([1], [1], mid="COV-005", snap="S2")])
        with self.assertRaises(ValueError):
            build_dashboard("S1", [card([1], [1]), card([1], [1])])
        with self.assertRaises(ValueError):
            card([1], [1], state="BAD")
        with self.assertRaises(ValueError):
            card([1], [1], mid="COV-099")
        d = build_dashboard("S1", [card([1], [1])], gate_result={"state": "BLOCKED"})
        self.assertEqual(len(d["missingMetrics"]), 23)
        self.assertEqual(d["gate"], {"state": "BLOCKED"})


if __name__ == "__main__":
    unittest.main()
