"""Cross-version denominator and obligation controls for EXT-134."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.verification.coverage_delta_scoped import compare_scoped

SCOPE = dict(project="fifo", profile="rtl", instance="top.fifo", metricKind="functional",
             toolVersion="1", runPlan="plan", instrumentation="bins", samplePolicy="sample",
             aggregation="atLeast")


def member(name, count=0, obligation="REQ1", **changes):
    return dict(dict(id=name, definitionDigest="def-" + name, obligationRefs=[obligation], obligationDigest="rev-" + obligation,
                     kind="normal", atLeast=1, status="measured", hitCount=count), **changes)


def side(members, version):
    return dict(scope=dict(SCOPE), snapshotId=version, manifestDigest="manifest-" + version,
                inventoryComplete=True, members=members)


class ScopedCoverageDeltaTest(unittest.TestCase):
    def test_string_completeness_and_changed_obligation_revision_are_not_gains(self):
        a, b = side([member("a")], "S1"), side([member("a", 1)], "S2")
        b["inventoryComplete"] = "false"
        r = compare_scoped(a, b)
        self.assertIsNone(r["common"]["rateDelta"])
        self.assertIsNone(r["candidate"]["denominator"])
        b["inventoryComplete"] = True
        b["members"][0]["obligationDigest"] = "new-revision"
        r = compare_scoped(a, b)
        self.assertEqual(r["obligationChanges"], ["a"])
        self.assertEqual(r["common"]["hitTransitions"]["gained_hit"], [])

    def test_denominator_changes_do_not_hide_hit_loss(self):
        a = side([member("a", 1), member("b"), member("c", 1), member("d", 1)], "S1")
        b = side([member("a"), member("b", 1), member("d", 1, kind="ignore"), member("e", 1)], "S2")
        before = deepcopy((a, b))
        r = compare_scoped(a, b)
        self.assertTrue(r["denominatorChanged"])
        self.assertEqual(r["outsideCommon"]["added"], ["e"])
        self.assertEqual(r["outsideCommon"]["removed"], ["c"])
        self.assertEqual(r["outsideCommon"]["newlyExcluded"], ["d"])
        self.assertEqual(r["common"]["hitTransitions"]["lost_hit"], ["a"])
        self.assertEqual(r["common"]["hitTransitions"]["gained_hit"], ["b"])
        self.assertEqual(r["common"]["rateDelta"], 0)
        self.assertEqual((a, b), before)

    def test_obligation_change_and_unobserved(self):
        a = side([member("a", 1), member("b", 1), member("c", 1)], "S1")
        b = side([member("a", 0, obligation="REQ2"), member("b", status="not_collected"),
                  member("c", obligationRefs=[])], "S2")
        r = compare_scoped(a, b)
        self.assertEqual(r["obligationChanges"], ["a"])
        self.assertEqual(r["outsideCommon"]["modified"], ["a"])
        self.assertEqual(r["outsideCommon"]["unresolvedDefinition"], ["c"])
        self.assertEqual(r["common"]["unmeasured"], ["b"])
        self.assertIsNone(r["common"]["rateDelta"])

    def test_other_profile_metric_or_run_plan_is_not_a_gain(self):
        for field in ("profile", "metricKind", "runPlan", "samplePolicy"):
            a, b = side([member("a")], "S1"), side([member("a", 1)], "S2")
            b["scope"][field] = "other"
            r = compare_scoped(a, b)
            self.assertFalse(r["comparable"])
            self.assertIsNone(r["common"]["rateDelta"])
            self.assertEqual(r["common"]["hitTransitions"]["gained_hit"], [])
            self.assertIn("scope_mismatch:" + field, r["blockedReasons"])

    def test_partial_inventory_is_not_removal(self):
        a, b = side([member("a"), member("b")], "S1"), side([member("a", 1)], "S2")
        b["inventoryComplete"] = False
        r = compare_scoped(a, b)
        self.assertEqual(r["outsideCommon"]["removed"], [])
        self.assertEqual(r["outsideCommon"]["unobservedCandidate"], ["b"])
        self.assertIsNone(r["common"]["rateDelta"])

    def test_not_applicable_is_separate_from_unmeasured(self):
        a = side([member("a", 1), member("b", 0)], "S1")
        b = side([member("a", kind="not_applicable"), member("b", status="not_collected")], "S2")
        r = compare_scoped(a, b)
        self.assertEqual(r["notApplicable"]["candidate"], ["a"])
        self.assertEqual(r["applicabilityChanges"], ["a"])
        self.assertEqual(r["common"]["unmeasured"], ["b"])
        self.assertEqual(r["counts"]["notApplicableCandidate"], 1)


if __name__ == "__main__":
    unittest.main()
