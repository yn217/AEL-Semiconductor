import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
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


if __name__ == "__main__":
    unittest.main()
