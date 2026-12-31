"""GUI-019 core tests (AJ-T21..T35 data-contract subset). No browser/GUI is exercised."""
import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import ai_judgment as aj  # noqa: E402

SOURCES = {"A1": "Full=1 のとき通常Writeは受け付けない", "A2": "WR_ACCEPT=0"}
EXPECTED = {"taskId": "t1", "snapshotId": "s1", "profileId": "p1", "instanceId": "i1",
            "inputManifestDigest": "sha256:m", "targetIds": ["R1"]}


def answer(**over):
    base = {"judgmentId": "j1", "taskId": "t1", "attemptId": "a1", "passId": "pA", "targetIds": ["R1"],
            "snapshotId": "s1", "profileId": "p1", "instanceId": "i1", "inputManifestDigest": "sha256:m",
            "conclusion": "MISMATCH", "evidence": [], "counterevidence": [{"note": "upper Interface not searched"}],
            "assumptions": [], "unknowns": [], "searchScope": "A1", "frontier": [], "proposedActions": [],
            "claims": [{"stableId": "c1", "field": "write", "statement": "Write forbidden",
                        "classification": "rule", "anchors": [{"anchorId": "A1", "quote": "通常Writeは受け付けない"}]}]}
    base.update(over)
    return json.dumps(base, ensure_ascii=False)


def check(raw=None):
    return aj.validate(raw or answer(), EXPECTED, SOURCES)


class JudgmentTests(unittest.TestCase):
    def test_invalid_target_and_collection_contract(self):
        for override in ({"targetIds": ["R1", "R1"]}, {"targetIds": [{}]},
                         {"counterevidence": None}, {"attemptId": ""}):
            with self.subTest(override=override):
                result = check(answer(**override))
                self.assertEqual(result["validationState"], "INVALID")
                self.assertEqual(aj.coverage(["R1"], [result])["missing"], ["R1"])

    def test_compare_invalid_and_partial_answers(self):
        self.assertFalse(aj.compare(check(), check("{bad"))["comparable"])
        raw = json.loads(answer())
        raw["claims"].append(None)
        partial = check(json.dumps(raw, ensure_ascii=False))
        self.assertEqual(partial["validationState"], "PARTIAL")
        self.assertTrue(aj.compare(check(), partial)["comparable"])
        self.assertEqual(aj.partial_adoption(partial, ["c1"])["claims"][0]["stableId"], "c1")
        raw["claims"].insert(0, {"stableId": "c1", "statement": "malformed"})
        partial = check(json.dumps(raw, ensure_ascii=False))
        self.assertEqual(aj.partial_adoption(partial, ["c1"])["claims"][0]["statement"], "Write forbidden")
        self.assertEqual(aj.compare(check(), partial)["claimDifferences"], [])

    def test_compare_scope_and_claim_fields(self):
        a = check()
        raw = json.loads(answer())
        raw["claims"][0]["statement"] = "Write allowed"
        b = check(json.dumps(raw, ensure_ascii=False))
        diff = aj.compare(a, b)
        self.assertEqual(diff["claimDifferences"][0]["fields"]["statement"]["b"], "Write allowed")
        raw["inputManifestDigest"] = "other"
        other = aj.compare(a, check(json.dumps(raw, ensure_ascii=False)))
        self.assertFalse(other["comparable"])
        self.assertIsNone(other["conclusionsAgree"])

    def test_duplicate_or_malformed_claim_is_invalid(self):
        raw = json.loads(answer())
        raw["claims"].append(copy.deepcopy(raw["claims"][0]))
        self.assertNotEqual(check(json.dumps(raw))["validationState"], "VALIDATED")
        raw["claims"] = [dict(raw["claims"][0], anchors=[{"anchorId": []}])]
        self.assertEqual(check(json.dumps(raw))["validationState"], "INVALID")

    def test_valid_answer_separates_layers(self):
        r = check()
        self.assertEqual(r["validationState"], "VALIDATED")
        self.assertEqual(r["humanReviewState"], "UNREVIEWED")
        c = r["claims"][0]
        self.assertTrue(c["quoteMatches"])
        self.assertEqual((c["semanticSupport"], c["humanApproval"]), ("UNREVIEWED", "UNREVIEWED"))

    def test_quote_mismatch_is_not_semantic_support(self):
        raw = json.loads(answer())
        raw["claims"][0]["anchors"][0]["quote"] = "存在しない文"
        r = check(json.dumps(raw, ensure_ascii=False))
        self.assertFalse(r["claims"][0]["quoteMatches"])
        self.assertEqual(r["claims"][0]["semanticSupport"], "UNREVIEWED")
        self.assertNotEqual(r["validationState"], "VALIDATED")
        with self.assertRaises(ValueError):
            aj.partial_adoption(r, ["c1"])

    def test_unmatched_quote_cannot_be_approved(self):
        raw = json.loads(answer())
        raw["claims"][0]["anchors"][0]["quote"] = "not present"
        result = check(json.dumps(raw))
        with self.assertRaises(ValueError):
            aj.review(result, "APPROVED", claim_ids=["c1"])

    def test_invalid_schema_and_json(self):
        self.assertEqual(check("{not json")["validationState"], "INVALID")
        d = json.loads(answer())
        del d["claims"]
        r = check(json.dumps(d))
        self.assertEqual(r["validationState"], "INVALID")
        with self.assertRaises(ValueError):
            aj.review(r, "APPROVED", claim_ids=["c1"])

    def test_bad_conclusion_rejected(self):
        self.assertEqual(check(answer(conclusion="PASS"))["validationState"], "INVALID")

    def test_missing_counterevidence_and_unapproved_assumptions_flagged(self):
        r = check(answer(counterevidence=[], assumptions=["x"]))
        self.assertIn("COUNTEREVIDENCE_NOT_SEARCHED", r["warnings"])
        self.assertIn("ASSUMPTIONS_UNAPPROVED", r["warnings"])

    def test_counterevidence_quotes_are_checked_without_semantic_approval(self):
        raw = json.loads(answer())
        raw["claims"][0]["counterevidence"] = [{"anchorId": "A2", "quote": "WR_ACCEPT=0"}]
        good = check(json.dumps(raw))
        self.assertEqual(good["claims"][0]["counterevidenceChecks"][0]["status"], "QUOTE_MATCHED")
        self.assertEqual(good["claims"][0]["semanticSupport"], "UNREVIEWED")
        raw["claims"][0]["counterevidence"][0]["quote"] = "invented"
        bad = check(json.dumps(raw))
        self.assertEqual(bad["validationState"], "INVALID")
        with self.assertRaises(ValueError):
            aj.review(bad, "APPROVED", claim_ids=["c1"])

    def test_confidence_not_probability(self):
        r = check(answer(confidence=0.99))
        self.assertIn("not a probability", r["displayConfidence"]["label"])

    def test_stale_snapshot_cannot_be_approved(self):
        r = check(answer(snapshotId="s0"))
        self.assertEqual(r["validationState"], "STALE")
        with self.assertRaises(ValueError):
            aj.review(r, "APPROVED", claim_ids=["c1"])

    def test_raw_digest_unchanged_by_processing(self):
        raw = answer()
        r = check(raw)
        self.assertEqual(r["rawArtifactDigest"], aj.digest(raw))
        self.assertNotEqual(aj.digest(raw), aj.digest(raw + " "))

    def test_review_rules(self):
        r = check()
        with self.assertRaises(ValueError):
            aj.review(r, "APPROVED")
        with self.assertRaises(ValueError):
            aj.review(r, "APPROVED", claim_ids=["zz"])
        with self.assertRaises(ValueError):
            aj.review(r, "REJECTED")
        rec = aj.review(r, "REJECTED", reason="no basis")
        self.assertFalse(rec["writesSource"])
        self.assertEqual(aj.review(r, "APPROVED", claim_ids=["c1"])["humanReviewState"], "APPROVED")

    def test_missing_anchor_makes_partial_or_invalid(self):
        d = json.loads(answer())
        bad = copy.deepcopy(d["claims"][0])
        bad["stableId"], bad["anchors"] = "c2", [{"anchorId": "NOPE", "quote": "x"}]
        d["claims"].append(bad)
        r = check(json.dumps(d, ensure_ascii=False))
        self.assertEqual(r["validationState"], "PARTIAL")
        with self.assertRaises(ValueError):
            aj.review(r, "APPROVED", claim_ids=["c2"])
        d["claims"] = [bad]
        self.assertEqual(check(json.dumps(d))["validationState"], "INVALID")

    def test_coverage_lists_missing_ids(self):
        r = check()
        cov = aj.coverage(["R1", "R2"], [r, check("{bad")])
        self.assertEqual(cov["missing"], ["R2"])
        self.assertEqual(cov["returned"], ["R1"])

    def test_compare_no_majority_and_independence_unknown(self):
        a = check()
        b = check(answer(passId="pB", conclusion="AMBIGUOUS"))
        cmp = aj.compare(a, b)
        self.assertFalse(cmp["conclusionsAgree"])
        self.assertEqual(cmp["independence"], "UNKNOWN")
        same = aj.compare(a, check(answer(passId="pA")))
        self.assertTrue(same["conclusionsAgree"])
        self.assertFalse(same["confirmed"])
        self.assertFalse(same["autoApproved"])
        self.assertEqual(same["independence"], "NOT_INDEPENDENT_SAME_SOURCE")

    def test_independent_review_requires_explicit_merge(self):
        independent = aj.validate(answer(passId='pB'), dict(EXPECTED, role='independent_review'), SOURCES)
        with self.assertRaisesRegex(ValueError, 'explicit merge'):
            aj.compare(check(), independent)
        self.assertTrue(aj.compare(check(), independent, merged=True)['comparable'])

    def test_claim_alignment_preserves_one_to_many_without_shared_ids(self):
        raw = json.loads(answer(passId='pB'))
        claim = raw['claims'][0]
        raw['claims'] = [dict(claim, stableId='b1'), dict(claim, stableId='b2')]
        result = aj.compare(check(), check(json.dumps(raw, ensure_ascii=False)))
        group = result['claimAlignment'][0]
        self.assertEqual((group['relation'], group['a'], group['b'], group['sharedAnchors']),
                         ('ONE_TO_MANY', ['c1'], ['b1', 'b2'], ['A1']))
        self.assertEqual(group['semanticSupport'], 'UNREVIEWED')

    def test_partial_adoption_is_draft_only(self):
        r = check()
        d = aj.partial_adoption(r, ["c1"])
        self.assertFalse(d["committed"])
        with self.assertRaises(ValueError):
            aj.partial_adoption(r, [])
        with self.assertRaises(ValueError):
            aj.partial_adoption(r, ["c1", "nope"])
        with self.assertRaises(ValueError):
            aj.partial_adoption(dict(r, validationState="INVALID"), ["c1"])


if __name__ == "__main__":
    unittest.main()
