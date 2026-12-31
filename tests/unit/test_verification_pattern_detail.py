from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from verification_pattern_detail import inspect_pattern, ORDER
from verification_pattern_detail import (FULL_WRITE_ONLY, FULL_READ_WRITE, evaluate_pattern,
                                         evaluate_checkpoint)



def pat(**kw):
    p = {"id": "P1", "lifecycle": "draft", "requirements": ["R1"], "preconditions": [{"id": "A", "text": "rst_n=1"}],
         "stimulus": [{"id": "S1", "event": "e", "repeat": 3, "action": "wr"}],
         "expected": [{"id": "CP1", "stimulusRef": "S1", "timing": "sample", "expected": "wr_accept=0",
                       "observables": ["wr_accept"], "obligationRefs": ["O1"]}]}
    p.update(kw)
    return p


OB = {"O1": {"requirementId": "R1"}}


def codes(r):
    return {d["code"] for d in r["diagnostics"]}


class T(unittest.TestCase):
    def test_schedule_end_condition_requires_manual_review(self):
        result = inspect_pattern(pat(), OB, schedule=[dict(stepRef='S1', endCondition='until full')])
        self.assertEqual(result['status'], 'manual-review')
        self.assertIn('manual-end-condition', codes(result))

    def test_draft_tbd_is_not_checked_even_with_evidence(self):
        p = pat(); p['expected'][0]['expected'] = 'TBD'
        result = inspect_pattern(p, OB, evidence={'CP1': 'pass'})
        self.assertEqual(result['status'], 'manual-review')
        self.assertIn('tbd-expected', codes(result))

    def test_ok_unknown_without_evidence(self):
        self.assertEqual(inspect_pattern(pat(), OB)["status"], "unknown")
        self.assertEqual(inspect_pattern(pat(), OB, evidence={"CP1": "pass"})["status"], "checked")

    def test_order_independent(self):
        p = pat(); p["expected"].append(dict(p["expected"][0], id="CP0"))
        q = pat(); q["expected"] = list(reversed(p["expected"]))
        self.assertEqual(codes(inspect_pattern(p, OB)), codes(inspect_pattern(q, OB)))

    def test_cycle_unknown_step_repeat_domain(self):
        sched = [{"stepRef": "S1", "dependsOn": ["S2"], "domainRef": "a"},
                 {"stepRef": "S2", "dependsOn": ["S1", "S9"], "domainRef": "b", "offset": 1, "repeat": 0}]
        p = pat(); p["stimulus"].append({"id": "S2", "event": "e", "repeat": 1, "action": "x"})
        c = codes(inspect_pattern(p, OB, schedule=sched))
        self.assertTrue({"dependency-cycle", "unknown-step", "bad-repeat", "cross-domain-offset"} <= c)

    def test_repeat_boundary_and_natural_language(self):
        p = pat(); p["stimulus"][0]["repeat"] = 0
        self.assertIn("bad-repeat", codes(inspect_pattern(p, OB)))
        p["stimulus"][0]["repeat"] = "until full"
        self.assertEqual(inspect_pattern(p, OB)["status"], "manual-review")

    def test_insufficient(self):
        self.assertIn("missing-stimulus", codes(inspect_pattern(pat(stimulus=[]), OB)))
        self.assertIn("missing-expected", codes(inspect_pattern(pat(expected=[]), OB)))
        p = pat(); p["expected"][0]["observables"] = []; p["expected"][0]["timing"] = " "
        self.assertTrue({"missing-observable", "missing-timing"} <= codes(inspect_pattern(p, OB)))

    def test_requirement_set_must_match(self):
        self.assertIn("requirement-mismatch", codes(inspect_pattern(pat(requirements=["R1", "R2"]), OB)))
        self.assertIn("unknown-obligation", codes(inspect_pattern(pat(), {})))

    def test_tbd_approval_and_missing_evidence(self):
        p = pat(lifecycle="approved"); p["expected"][0]["expected"] = "TBD"
        self.assertIn("tbd-approved", codes(inspect_pattern(p, OB)))
        self.assertIn("missing-evidence", codes(inspect_pattern(pat(), OB, evidence={})))

    def test_stage_order(self):
        p = pat(stimulus=[]); p["expected"][0]["obligationRefs"] = ["ZZ"]
        stages = [d["stage"] for d in inspect_pattern(p, OB)["diagnostics"]]
        self.assertEqual(stages, sorted(stages, key=ORDER.index))


HOLD = {"before": 2, "after": 2}
GOOD = {"CP1": {1: 0, 2: 0, 3: 0}, "CP2": {i: HOLD for i in (1, 2, 3)},
        "CP3": {1: 8, 2: 8, 3: 8}, "CP4": {i: {"before": "m", "after": "m"} for i in (1, 2, 3)}}


class FifoDetailTest(unittest.TestCase):
    def test_sparse_large_repeat_does_not_materialize_iterations(self):
        result = evaluate_checkpoint(FULL_WRITE_ONLY['checkpoints'][0],
                                     dict(FULL_WRITE_ONLY, repeat=10**12), {1: 0}, 'all')
        self.assertEqual((result['status'], result['missingCount']), ('unknown', 10**12 - 1))
        self.assertEqual(result['evaluated'], [1])

    def test_fixture_matches_spec(self):
        p = FULL_WRITE_ONLY
        self.assertEqual(p["pre"], dict(rst_n=1, occupancy=8, rd_en=0))
        self.assertEqual(p["stimulus"]["edges"], 3)
        self.assertEqual([(c["id"], c["phase"], c["expect"]) for c in p["checkpoints"]],
                         [("CP1", "sample", 0), ("CP2", "post", "hold"),
                          ("CP3", "post", 8), ("CP4", "post", "unchanged")])
        rw = FULL_READ_WRITE["checkpoints"]
        self.assertEqual([(c["signal"], c["expect"]) for c in rw],
                         [("wr_accept", 0), ("rd_accept", 1), ("occupancy", 7)])

    def test_all_pass(self):
        self.assertEqual(evaluate_pattern(FULL_WRITE_ONLY, GOOD, "all")["status"], "pass")

    def test_read_write_case_separate(self):
        obs = {"CP1": {1: 0}, "CP2": {1: 1}, "CP3": {1: 7}}
        self.assertEqual(evaluate_pattern(FULL_READ_WRITE, obs, "all")["status"], "pass")
        obs["CP3"] = {1: 8}
        self.assertEqual(evaluate_pattern(FULL_READ_WRITE, obs, "all")["status"], "fail")

    def test_one_unevaluated_is_incomplete_not_borrowed(self):
        obs = {k: v for k, v in GOOD.items() if k != "CP4"}
        r = evaluate_pattern(FULL_WRITE_ONLY, obs, "all")
        self.assertEqual(r["status"], "incomplete")
        self.assertEqual([c["status"] for c in r["checkpoints"]], ["pass"] * 3 + ["unknown"])

    def test_fail_dominates(self):
        obs = dict(GOOD, CP3={1: 8, 2: 7, 3: 8})
        self.assertEqual(evaluate_pattern(FULL_WRITE_ONLY, obs, "all")["status"], "fail")

    def test_partial_repeat_not_all_pass(self):
        obs = dict(GOOD, CP1={1: 0})
        self.assertEqual(evaluate_pattern(FULL_WRITE_ONLY, obs, "all")["checkpoints"][0]["status"],
                         "unknown")
        self.assertEqual(evaluate_pattern(FULL_WRITE_ONLY, obs, "first")["status"], "pass")

    def test_unspecified_repeat_policy_is_unknown(self):
        r = evaluate_pattern(FULL_WRITE_ONLY, GOOD)
        self.assertEqual(r["status"], "incomplete")
        self.assertTrue(r["repeatNote"])

    def test_malformed_and_invalid_repeat(self):
        cp = FULL_WRITE_ONLY["checkpoints"][0]
        self.assertEqual(evaluate_checkpoint(cp, dict(FULL_WRITE_ONLY, repeat=0), {}, "all")["status"],
                         "unknown")
        self.assertEqual(evaluate_checkpoint(cp, FULL_WRITE_ONLY, {1: True}, "first")["status"],
                         "unknown")
        self.assertEqual(evaluate_checkpoint(FULL_WRITE_ONLY["checkpoints"][1], FULL_WRITE_ONLY,
                                             {1: 2}, "first")["status"], "unknown")

    def test_na_only_when_approved_and_unobserved(self):
        self.assertEqual(evaluate_pattern(FULL_WRITE_ONLY, {}, "all", not_applicable=True)["status"], "NA")
        self.assertEqual(evaluate_pattern(FULL_WRITE_ONLY, {}, "all")["status"], "incomplete")
        self.assertEqual(evaluate_pattern(dict(FULL_WRITE_ONLY, checkpoints=[]), {}, "all")["status"],
                         "incomplete")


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

    def test_pass_na_mix_is_incomplete_and_no_required_is_unknown(self):
        self.assertEqual(verdict([cp("A"), cp("B", "na", "none", naApproved=True)])["status"], "incomplete")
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
