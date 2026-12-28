from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from coverage_delta import compare

SCOPE = dict(profile="rtl", instance="tb.i0", toolVersion="1", runPlan="p")


def mem(i, hit=1, digest=None, kind="normal", status="measured", at_least=1):
    return dict(id=i, definitionDigest=digest or "d-" + i, kind=kind, atLeast=at_least, status=status,
                hitCount=hit if status == "measured" else None)


def side(members, scope=SCOPE, complete=True):
    return dict(scope=scope, inventoryComplete=complete, members=members)


def fifo(full_hit):
    names = [f"{s}_{w}{r}" for s in ("empty", "middle", "full") for w in (0, 1) for r in (0, 1)]
    return [mem(n, 0 if n == "full_11" and not full_hit else 1) for n in names]


class CoverageDeltaTest(unittest.TestCase):
    def test_normal_control_one_to_one(self):
        r = compare(side(fifo(False)), side(fifo(True)))
        self.assertEqual(r["common"]["hitTransitions"]["gained_hit"], ["full_11"])
        self.assertEqual(r["common"]["rateDelta"], round(100 / 12, 2))
        self.assertEqual(r["status"], "eligible_scoped")

    def test_removed_bin_not_a_improvement(self):
        new = [m for m in fifo(False) if m["id"] != "full_11"]
        r = compare(side(fifo(False)), side(new))
        self.assertEqual(r["outsideCommon"]["removed"], ["full_11"])
        self.assertTrue(r["denominatorChanged"])
        self.assertEqual(r["candidate"]["referenceRate"], 100.0)
        self.assertEqual(r["common"]["rateDelta"], 0.0)

    def test_lost_hit_and_gain_offset_separately(self):
        old = [mem("a", 1), mem("b", 0)]
        new = [mem("a", 0), mem("b", 1)]
        r = compare(side(old), side(new))
        self.assertEqual(r["common"]["hitTransitions"]["lost_hit"], ["a"])
        self.assertEqual(r["common"]["hitTransitions"]["gained_hit"], ["b"])
        self.assertEqual(r["common"]["rateDelta"], 0.0)

    def test_profile_mismatch_no_delta(self):
        r = compare(side([mem("a")]), side([mem("a")], scope=dict(SCOPE, profile="gate")))
        self.assertFalse(r["comparable"])
        self.assertIsNone(r["common"]["rateDelta"])
        self.assertIn("scope_mismatch:profile", r["blockedReasons"])
        self.assertEqual(r['common']['hitTransitions']['retained_hit'], [])

    def test_partial_inventory_and_missing_identity_are_not_removals(self):
        r = compare(side([mem('a'), mem('b')]), side([mem('a')], complete=False))
        self.assertEqual(r['outsideCommon']['removed'], [])
        self.assertEqual(r['outsideCommon']['unobservedCandidate'], ['b'])
        self.assertIsNone(r['denominatorChanged'])
        a = mem('a')
        del a['definitionDigest']
        r = compare(side([a]), side([a]))
        self.assertEqual(r['outsideCommon']['unresolvedDefinition'], ['a'])
        self.assertIsNone(r['common']['rateDelta'])

    def test_duplicate_ids_and_missing_scope_do_not_compare(self):
        with self.assertRaises(ValueError):
            compare(side([mem('a'), mem('a')]), side([mem('a')]))
        r = compare(side([mem('a')], scope={}), side([mem('a')], scope={}))
        self.assertFalse(r['comparable'])
        self.assertIsNone(r['common']['rateDelta'])

    def test_modified_definition_and_exclusion(self):
        old = [mem("a"), mem("b"), mem("c")]
        new = [mem("a", digest="changed"), mem("b", kind="ignore"), mem("c")]
        r = compare(side(old), side(new))
        self.assertEqual(r["outsideCommon"]["modified"], ["a"])
        self.assertEqual(r["outsideCommon"]["newlyExcluded"], ["b"])
        self.assertEqual(r["common"]["eligible"], 1)

    def test_obligation_mismatch_leaves_common_denominator(self):
        old = [dict(mem("a"), obligationRefs=["O1"]), dict(mem("b"), obligationRefs=["O2"])]
        new = [dict(mem("a"), obligationRefs=["O1"]), dict(mem("b"), obligationRefs=["O3"])]
        r = compare(side(old), side(new))
        self.assertEqual(r["outsideCommon"]["modified"], ["b"])
        self.assertEqual(r["common"]["eligible"], 1)
        self.assertTrue(r["denominatorChanged"])

    def test_atleast_threshold_not_hit_gt_zero(self):
        r = compare(side([mem("a", 1, at_least=3)]), side([mem("a", 5, at_least=3)]))
        self.assertEqual(r["common"]["hitTransitions"]["gained_hit"], ["a"])

    def test_unmeasured_is_not_zero(self):
        r = compare(side([mem("a"), mem("b")]), side([mem("a"), mem("b", status="not_collected")]))
        self.assertEqual(r["common"]["unmeasured"], ["b"])
        self.assertIsNone(r["common"]["rateDelta"])
        self.assertEqual(r["status"], "partial")
        self.assertIsNone(r["candidate"]["referenceRate"])

    def test_incomplete_inventory_blocks_rate(self):
        r = compare(side([mem("a")]), side([mem("a")], complete=False))
        self.assertIsNone(r["common"]["rateDelta"])
        self.assertIn("inventory_incomplete", r["blockedReasons"])

    def test_empty_common_is_null(self):
        r = compare(side([mem("a")]), side([mem("z")]))
        self.assertIsNone(r["common"]["rateDelta"])
        self.assertEqual(r["outsideCommon"]["added"], ["z"])

    def test_bad_hitcount_unknown(self):
        bad = mem("a")
        bad["hitCount"] = -1
        r = compare(side([mem("a")]), side([bad]))
        self.assertEqual(r["common"]["unknown"], ["a"])
        self.assertIsNone(r["common"]["rateDelta"])


if __name__ == "__main__":
    unittest.main()

class EqualSizeDenominatorTest(unittest.TestCase):
    def test_replaced_member_changes_denominator_identity(self):
        result = compare(side([mem("a")]), side([mem("b")]))
        self.assertTrue(result["denominatorChanged"])
        self.assertEqual(result["outsideCommon"]["added"], ["b"])
        self.assertIsNone(result["common"]["rateDelta"])
