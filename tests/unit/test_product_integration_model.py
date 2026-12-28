import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import product_integration_review as pir
from model_loader import check_release_scope, is_mvp_must, STAGE_NAMES, M2_SPEC_TO_DEV_TASK


def scope(**kw):
    base = {"stage": "M2", "baselineCommit": "a" * 40, "requirementIds": ["PRD-001"],
            "acceptanceIds": ["AT-001"], "devTaskIds": ["DEV-019", "DEV-020"], "excludedIds": ["PRD-020"],
            "policyDigest": "b" * 64, "approvalRef": None}
    base.update(kw)
    return base


class ProductIntegrationModelTest(unittest.TestCase):
    def test_m2_defined(self):
        self.assertEqual(check_release_scope(scope()), ("defined", []))

    def test_stages(self):
        self.assertEqual(list(STAGE_NAMES), ["M0", "M1", "M2", "M3", "M4", "M5"])
        for s in ("M0", "M1", "M3", "M4", "M5"):
            status, diag = check_release_scope(scope(stage=s))
            self.assertEqual(status, "unknown")
            self.assertEqual(diag[0]["code"], "STAGE_POLICY_NOT_REVIEWED")

    def test_unknown_stage_invalid(self):
        self.assertEqual(check_release_scope(scope(stage="M6"))[0], "invalid")

    def test_missing_and_extra_fields(self):
        s = scope()
        del s["policyDigest"]
        self.assertEqual(check_release_scope(s)[0], "invalid")
        self.assertEqual(check_release_scope(scope(priority="P0"))[0], "invalid")

    def test_bad_values(self):
        for kw in ({"baselineCommit": "abc"}, {"policyDigest": "x"}, {"devTaskIds": ["DEV-1"]},
                   {"requirementIds": ["PRD-001", "PRD-001"]}):
            self.assertEqual(check_release_scope(scope(**kw))[0], "invalid", kw)

    def test_included_and_excluded(self):
        status, diag = check_release_scope(scope(excludedIds=["PRD-001"]))
        self.assertEqual((status, diag[0]["code"]), ("invalid", "INCLUDED_AND_EXCLUDED"))

    def test_m2_requires_dev019_020(self):
        status, diag = check_release_scope(scope(devTaskIds=["DEV-019"]))
        self.assertEqual((status, diag[0]["code"]), ("invalid", "M2_DEV_TASK_MISSING"))

    def test_spec_mapping(self):
        self.assertEqual(M2_SPEC_TO_DEV_TASK, {"33": "DEV-019", "34": "DEV-020", "35": "DEV-019", "36": "DEV-020"})

    def test_p0_is_not_mvp_must(self):
        self.assertFalse(is_mvp_must({"priority": "P0"}))
        self.assertFalse(is_mvp_must({"mvpMust": "true"}))
        self.assertTrue(is_mvp_must({"priority": "P0", "mvpMust": True}))


D = "a" * 64
GOOD = dict(reviewId="REV-01", targetDigests={"docs/100-product-integration-acceptance.md": D},
            findingIds=["F-1"], diffRefs=["abc"], verification=dict(result="pass", command="x", artifactRefs=["log-REV-01"]),
            approval=dict(state="approved", approverKind="human", approver="yn217", decidedAt="2026-12-22"))
CUR = {"docs/100-product-integration-acceptance.md": D}
GOOD["approval"]["reviewDigest"] = pir.review_digest(GOOD)


def evidence_bundle(reviews):
    records, digests = {}, {}
    for review in reviews:
        for ref in review["verification"].get("artifactRefs", []):
            records[ref] = dict(reviewId=review["reviewId"], targetDigests=review["targetDigests"],
                                provenance="execution", result="pass", command=review["verification"]["command"],
                                testId="review-check", environment="local", expected=True, actual=True,
                                artifactDigest="b" * 64)
            digests[ref] = "b" * 64
    return records, digests


def status(review, current=CUR):
    records, digests = evidence_bundle([review])
    return pir.review_status(review, current, list(CUR), records, digests)


class ProductIntegrationTest(unittest.TestCase):
    def mod(self, **kw):
        r = copy.deepcopy(GOOD)
        r.update(kw)
        if "reviewId" in kw:
            r["verification"]["artifactRefs"] = ["log-" + r["reviewId"]]
        if "approval" not in kw:
            r["approval"]["reviewDigest"] = pir.review_digest(r)
        return r

    def test_valid_review_passes(self):
        self.assertEqual(pir.check_review(GOOD, CUR), [])
        self.assertEqual(status(GOOD), "pass")
        self.assertEqual(pir.review_status(GOOD, CUR), "unknown")
        self.assertEqual(pir.review_status(GOOD), "unknown")

    def test_stale_digest(self):
        self.assertEqual(status(GOOD, {"docs/100-product-integration-acceptance.md": "b" * 64}), "stale")

    def test_pass_requires_current_inventory_and_bound_evidence(self):
        records, digests = evidence_bundle([GOOD])
        self.assertEqual(pir.review_status(GOOD, CUR, None, records, digests), "unknown")
        self.assertEqual(pir.review_status(GOOD, CUR, list(CUR), records, {}), "unknown")
        altered = copy.deepcopy(GOOD)
        altered["findingIds"].append("F-2")
        self.assertEqual(pir.review_status(altered, CUR, list(CUR), records, digests), "unknown")
        for field, value in (("provenance", "DEMO"), ("result", "not_run"),
                             ("targetDigests", {}), ("reviewId", "REV-02"), ("synthetic", True),
                             ("synthetic", "false"), ("freshness", "unknown"), ("actual", False),
                             ("environment", "")):
            with self.subTest(field=field):
                changed = copy.deepcopy(records)
                changed["log-REV-01"][field] = value
                self.assertEqual(pir.review_status(GOOD, CUR, list(CUR), changed, digests), "unknown")

    def test_local_digest_inventory_tracks_file_changes(self):
        import hashlib
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "docs").mkdir()
            source = root / "docs" / "a.md"
            source.write_bytes(b"first")
            first = pir.current_file_digests(root, ["docs/a.md"])
            self.assertEqual(first["docs/a.md"], hashlib.sha256(b"first").hexdigest())
            source.write_bytes(b"second")
            self.assertNotEqual(first, pir.current_file_digests(root, ["docs/a.md"]))
            with self.assertRaises(ValueError):
                pir.current_file_digests(root, ["../outside"])

    def test_missing_fields_are_unknown(self):
        self.assertEqual(pir.review_status({}), "unknown")
        self.assertEqual(pir.review_status(self.mod(targetDigests={})), "unknown")

    def test_ai_approval_rejected(self):
        r = self.mod(approval=dict(state="approved", approverKind="ai", approver="x", decidedAt="t"))
        self.assertIn("APPROVAL_NOT_HUMAN", pir.check_review(r))
        self.assertEqual(pir.review_status(r), "unknown")

    def test_not_run_or_unapproved_is_incomplete(self):
        self.assertEqual(pir.review_status(self.mod(verification=dict(result="not_run"))), "incomplete")
        self.assertEqual(pir.review_status(self.mod(approval=dict(state="unapproved"))), "incomplete")

    def test_fail_and_duplicate_ids(self):
        self.assertEqual(pir.review_status(self.mod(verification=dict(result="fail"))), "fail")
        self.assertIn("FINDINGIDS_DUPLICATE", pir.check_review(self.mod(findingIds=["a", "a"])))

    def test_no_rate_conversion(self):
        self.assertIn("FORBIDDEN_RATE:releaseRate", pir.check_review(self.mod(releaseRate=0.9)))

    def test_rate_keys_nested_and_all_names(self):
        for k in sorted(pir.FORBIDDEN_RATE_KEYS):
            self.assertIn(f"FORBIDDEN_RATE:{k}", pir.check_review(self.mod(**{k: 1})))
        r = self.mod(verification=dict(result="pass", detail=[{"releaseRate": 0.5}]))
        self.assertIn("FORBIDDEN_RATE:verification.detail[0].releaseRate", pir.check_review(r))

    def test_rev01_document_coverage(self):
        docs = ["docs/100-product-integration-acceptance.md", "docs/01-product-requirements.md"]
        self.assertIn("DOCUMENT_NOT_COVERED:docs/01-product-requirements.md",
                      pir.check_review(GOOD, CUR, docs))
        self.assertEqual(pir.check_review(GOOD, CUR, docs[:1]), [])
        other = self.mod(reviewId="REV-02")
        self.assertEqual(pir.check_review(other, CUR, docs), [])

    def test_save_load_round_trip(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(pir.load_reviews(Path(d) / "none"), [])
            pir.save_review(GOOD, d)
            loaded = pir.load_reviews(d)
            self.assertEqual(loaded, [GOOD])
            records, digests = evidence_bundle(loaded)
            self.assertEqual(pir.summarize(loaded, CUR, list(CUR), records, digests)["reviews"]["REV-01"], "pass")
            with self.assertRaises(ValueError):
                pir.save_review(self.mod(reviewId="REV-99"), d)

    def test_summary_missing_reviews_unknown(self):
        records, digests = evidence_bundle([GOOD])
        s = pir.summarize([GOOD], CUR, list(CUR), records, digests)
        self.assertEqual(s["reviews"]["REV-01"], "pass")
        self.assertEqual(s["reviews"]["REV-02"], "unknown")
        self.assertFalse(s["allPass"])
        self.assertEqual(pir.summarize([GOOD, GOOD], CUR)["reviews"]["REV-01"], "unknown")
        full = [self.mod(reviewId=i) for i in pir.REVIEW_IDS]
        records, digests = evidence_bundle(full)
        self.assertTrue(pir.summarize(full, CUR, list(CUR), records, digests)["allPass"])

    def test_schema_enum_matches(self):
        s = pir.load_schema()
        self.assertEqual(tuple(s["properties"]["reviewId"]["enum"]), pir.REVIEW_IDS)


if __name__ == "__main__":
    unittest.main()
