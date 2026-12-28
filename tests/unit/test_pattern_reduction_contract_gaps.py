from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from pattern_reduction import (validate_comparison_input, classify_stimulus, scope_mismatch, checkpoint_matches,
                               build_merge_proposal, quality_rates, apply_merge_proposal, INPUT_FIELDS)


def full_input():
    d = {f: "v" for f in INPUT_FIELDS}
    d.update(leftRef="L", rightRef="R")
    return d


class ComparisonInputTest(unittest.TestCase):
    def test_complete(self):
        self.assertEqual(validate_comparison_input(full_input()), dict(result="ok", unresolved=[]))

    def test_each_missing_field_is_unknown(self):
        for f in INPUT_FIELDS:
            d = full_input()
            del d[f]
            r = validate_comparison_input(d)
            self.assertEqual((r["result"], r["unresolved"]), ("unknown", [f]))
            d[f] = ""
            self.assertEqual(validate_comparison_input(d)["unresolved"], [f])

    def test_non_dict_and_same_ref(self):
        self.assertEqual(validate_comparison_input(None)["result"], "unknown")
        self.assertEqual(validate_comparison_input(dict(full_input(), rightRef="L"))["result"], "unknown")


class UnjudgedTest(unittest.TestCase):
    def test_timeout_unsupported_unknown(self):
        for st in ("timeout", "unsupported", "unknown"):
            self.assertEqual(classify_stimulus(dict(status=st), {1})["result"], "unknown")
            self.assertEqual(classify_stimulus({1}, dict(status=st))["result"], "unknown")
            self.assertEqual(classify_stimulus({1}, {1}, legal=dict(status=st))["result"], "unknown")

    def test_unresolved_inputs(self):
        self.assertEqual(classify_stimulus(None, {1})["result"], "unknown")
        self.assertEqual(classify_stimulus({1}, {1}, legal="x")["result"], "unknown")
        self.assertEqual(classify_stimulus([], [])["result"], "empty")

    def test_scope_versions(self):
        a = dict(snapshotId="s", profileId="p", scopeDigest="d", signatureVersion="1",
                 assumptionDigest="a", checkerSemanticsVersion="1")
        self.assertEqual(scope_mismatch(a, dict(a, signatureVersion="2")), ["signatureVersion"])
        self.assertEqual(scope_mismatch(a, dict(a, checkerSemanticsVersion="2")), ["checkerSemanticsVersion"])
        self.assertEqual(scope_mismatch(dict(a, snapshotId=""), dict(a, snapshotId="")), ["snapshotId"])

    def test_checkpoint_missing_key_unknown(self):
        c = dict(observable="x", domain="clk", edge="pos", phase="post", type="int",
                 expected="x==0", condition="c", obligationId="O", quantifier="all")
        for k in c:
            self.assertEqual(checkpoint_matches(c, {kk: v for kk, v in c.items() if kk != k}), "unknown")
            self.assertEqual(checkpoint_matches(c, dict(c, **{k: "other"})), "mismatch")


class NoSilentMergeTest(unittest.TestCase):
    def _pats(self, field, other):
        base = dict(profileId="p", signatureVersion="1", resetAssumption="r", transactionId="t",
                    resourceCoordinate="c", terminationCondition="e", cost=1,
                    covers=[dict(key="o1", basis="exact", sourceRefs=["spec#1"])])
        return [dict(base, id="OLD"), dict(base, id="NEW", **{field: other})]

    def test_mismatches_block(self):
        for f in ("profileId", "signatureVersion", "resetAssumption", "transactionId",
                  "resourceCoordinate", "terminationCondition"):
            m = build_merge_proposal("M", ["OLD"], ["NEW"], self._pats(f, "x"), "d")
            self.assertFalse(m["approvable"], f)
            self.assertTrue(any(f in d for d in m["diagnostics"]), f)
            self.assertEqual(m["obligationMappings"], [])

    def test_unresolved_side_blocks(self):
        pats = self._pats("profileId", "p")
        del pats[1]["resetAssumption"]
        self.assertFalse(build_merge_proposal("M", ["OLD"], ["NEW"], pats, "d")["approvable"])

    def test_same_conditions_approvable(self):
        self.assertTrue(build_merge_proposal("M", ["OLD"], ["NEW"], self._pats("profileId", "p"), "d")["approvable"])


class RatesTest(unittest.TestCase):
    def test_rates(self):
        r = quality_rates(dict(obligationMapping=(3, 4), evidenceResolution=(0, 5), conditionSplit=(1, 1),
                               observationMapping=(0, 0), falseAlarm=None))
        self.assertEqual((r["obligationMappingRate"], r["evidenceResolutionRate"], r["conditionSplitRate"]),
                         (0.75, 0.0, 1.0))
        self.assertIsNone(r["observationMappingRate"])
        self.assertIsNone(r["falseAlarmRate"])
        self.assertIsNone(r["combinedScore"])

    def test_invalid_pairs_are_none(self):
        r = quality_rates(dict(obligationMapping=(5, 4), evidenceResolution=(-1, 4), conditionSplit="x",
                               falseAlarm=(True, 1)))
        self.assertTrue(all(r[k] is None for k in ("obligationMappingRate", "evidenceResolutionRate",
                                                   "conditionSplitRate", "falseAlarmRate")))
        self.assertIsNone(quality_rates(None)["observationMappingRate"])


class CasTest(unittest.TestCase):
    def setUp(self):
        cover = [dict(key="o1", basis="exact", sourceRefs=["spec#1"])]
        guard = dict(profileId="p", signatureVersion="1", resetAssumption="r", transactionId="t",
                     resourceCoordinate="c", terminationCondition="e", costUnit="case")
        self.pats = [dict(guard, id="OLD", cost=2, covers=cover), dict(guard, id="NEW", cost=1, covers=cover)]
        self.state = dict(version=3, patterns=["OLD", "NEW"], aliases={})
        self.prop = build_merge_proposal("M", ["OLD"], ["NEW"], self.pats, "dg")

    def test_apply(self):
        r = apply_merge_proposal(self.state, self.prop, self.pats, 3, "dg")
        self.assertTrue(r["applied"])
        self.assertEqual(r["state"], dict(version=4, patterns=["NEW"], aliases={"OLD": "NEW"}))
        self.assertEqual(self.state["patterns"], ["OLD", "NEW"])

    def test_conflicts_roll_back(self):
        for args in ((self.state, self.prop, self.pats, 2, "dg"), (self.state, self.prop, self.pats, 3, "other")):
            r = apply_merge_proposal(*args)
            self.assertFalse(r["applied"])
            self.assertIs(r["state"], self.state)

    def test_changed_patterns_rejected(self):
        changed = [self.pats[0], dict(self.pats[1], covers=[])]
        r = apply_merge_proposal(self.state, self.prop, changed, 3, "dg")
        self.assertFalse(r["applied"])
        self.assertEqual(self.state["version"], 3)

    def test_unapprovable_and_missing_state(self):
        bad = build_merge_proposal("M", ["OLD"], ["NEW"], [self.pats[0], dict(self.pats[1], covers=[])], "dg")
        self.assertFalse(apply_merge_proposal(self.state, bad, [self.pats[0], dict(self.pats[1], covers=[])],
                                              3, "dg")["applied"])
        state = dict(version=3, patterns=["NEW"], aliases={})
        self.assertFalse(apply_merge_proposal(state, self.prop, self.pats, 3, "dg")["applied"])


if __name__ == "__main__":
    unittest.main()
