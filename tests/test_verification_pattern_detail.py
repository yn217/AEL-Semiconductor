from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification_pattern_detail import pattern_verdict


def cp(i, result="pass", fresh="current", required=True, **kw):
    return dict(id=i, result=result, freshness=fresh, required=required, **kw)


def verdict(cps):
    return pattern_verdict("default", "S1", cps)


class PatternVerdictTest(unittest.TestCase):
    def test_all_pass_and_fail_precedence(self):
        self.assertEqual(verdict([cp("A"), cp("B")])["status"], "pass")
        self.assertEqual(verdict([cp("A"), cp("B", "fail"), cp("C", "not_run", "none")])["status"], "fail")

    def test_one_unevaluated_of_four_is_incomplete(self):  # VPD-D03
        cps = [cp("A"), cp("B"), cp("C"), cp("D", "not_run", "none")]
        self.assertEqual(verdict(cps)["status"], "incomplete")

    def test_optional_checkpoints_do_not_affect(self):
        self.assertEqual(verdict([cp("A"), cp("B", "fail", required=False)])["status"], "pass")

    def test_all_approved_na(self):
        self.assertEqual(verdict([cp("A", "na", "none", naApproved=True)])["status"], "na")
        self.assertEqual(verdict([cp("A", "na", "none")])["status"], "incomplete")

    def test_pass_na_mix_and_no_required_are_unknown(self):
        self.assertEqual(verdict([cp("A"), cp("B", "na", "none", naApproved=True)])["status"], "unknown")
        self.assertEqual(verdict([cp("A", required=False)])["status"], "unknown")
        self.assertEqual(verdict([])["status"], "unknown")

    def test_freshness_kept_separate_from_result(self):
        v = verdict([cp("A", "pass", "stale")])
        self.assertEqual(v["status"], "incomplete")
        self.assertEqual((v["checkpoints"][0]["result"], v["checkpoints"][0]["freshness"]), ("pass", "stale"))
        self.assertEqual(verdict([cp("A", "pass", "demo")])["status"], "incomplete")

    def test_other_profile_or_snapshot_not_mixed(self):
        v = verdict([cp("A", profileId="other")])
        self.assertEqual((v["status"], v["checkpoints"][0]["mismatch"]), ("incomplete", True))
        self.assertEqual(verdict([cp("A", "fail", snapshotId="S0")])["status"], "incomplete")

    def test_invalid_input_rejected(self):
        for bad in ([cp("A"), cp("A")], [cp("A", "weird")], [cp("A", fresh="old")], [dict(result="pass")]):
            with self.assertRaises(ValueError):
                verdict(bad)


if __name__ == "__main__":
    unittest.main()
