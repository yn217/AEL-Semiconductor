import sys
import unittest
import ast
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import coherency_contract as core
import coherency_view as cv

S = dict(snapshotId="s1", profileId="p")


class ViewTests(unittest.TestCase):
    def test_candidate_version_fields_and_unknown_outcome_rules(self):
        rec = dict(id="a", lineRef="L", agentRef="A", snapshotId="s1", profileId="p", dirty=True)
        self.assertEqual(cv.line_state_table([rec], "s1", "p")[0]["rows"][0]["status"], "observed")
        lit = dict(id="LT", snapshotId="s1", profileId="p", allowedOutcomes=[dict(r=1)], forbiddenOutcomes="unknown")
        obs = dict(id="o", snapshotId="s1", profileId="p", outcome=dict(r=1))
        self.assertEqual(cv.litmus_results(lit, [obs], "s1", "p")[0]["status"], "unknown")

    def test_lines_not_merged(self):
        t = cv.line_state_table([dict(id="a", lineRef="L0", agentRef="A0", stateRef="M", **S),
                                 dict(id="b", lineRef="L1", agentRef="A1", stateRef="M", **S)], "s1", "p")
        self.assertEqual([x["lineRef"] for x in t], ["L0", "L1"])
        self.assertEqual(len(t[0]["rows"]), 1)

    def test_missing_fields_unknown_not_zero(self):
        r = cv.line_state_table([dict(id="a", lineRef="L0", agentRef="A0", **S)], "s1", "p")[0]["rows"][0]
        self.assertEqual((r["dirty"], r["owner"], r["sharers"], r["state"]), ("unknown",) * 4)
        r = cv.line_state_table([dict(id="a", lineRef="L0", agentRef="A0", dirty=False, sharers=[], **S)], "s1", "p")[0]["rows"][0]
        self.assertEqual((r["dirty"], r["sharers"]), (False, []))

    def test_stale_and_missing_ref(self):
        t = cv.line_state_table([dict(id="a", lineRef="L0", agentRef="A0", snapshotId="s0", profileId="p"),
                                 dict(id="b", agentRef="A0", **S)], "s1", "p")
        self.assertEqual(t[0]["rows"][0]["reason"], "stale_snapshot_or_profile")
        self.assertEqual(t[1]["rows"][0]["reason"], "ref_missing")

    def test_timeline_order_and_unordered(self):
        ops = [dict(id="2", kind="evict", lineRef="L0", requesterRef="A0", time=5, **S),
               dict(id="1", kind="write", lineRef="L0", requesterRef="A0", time=1, **S),
               dict(id="3", kind="snoop", lineRef="L0", requesterRef="A0", **S),
               dict(id="4", kind="read", lineRef="L0", requesterRef="A0", time=2, profileId="q", snapshotId="s1")]
        a = cv.agent_timeline(ops, "s1", "p")[0]
        self.assertEqual([e["recordId"] for e in a["ordered"]], ["1", "2"])
        self.assertEqual({e["recordId"]: e["reason"] for e in a["unordered"]},
                         {"3": "time_missing", "4": "stale_snapshot_or_profile"})

    def test_litmus(self):
        lit = dict(id="LT", allowedOutcomes=[dict(r0=1, r1=1)], forbiddenOutcomes=[dict(r0=0, r1=0)], **S)
        obs = [dict(id="o1", outcome=dict(r1=1, r0=1), **S), dict(id="o2", outcome=dict(r0=0, r1=0), **S),
               dict(id="o3", outcome=dict(r0=1, r1=0), **S), dict(id="o4", outcome=dict(r0=1, r1=1), snapshotId="s0", profileId="p")]
        r = cv.litmus_results(lit, obs, "s1", "p")
        self.assertEqual([(x["status"], x["reason"]) for x in r],
                         [("pass", "allowed_outcome"), ("fail", "forbidden_outcome_observed"),
                          ("unknown", "outcome_not_listed"), ("unknown", "stale_snapshot_or_profile")])

    def test_litmus_edges(self):
        self.assertEqual(cv.litmus_results(dict(id="L", **S), [], "s1", "p")[0]["reason"], "expectation_undefined")
        lit = dict(id="L", allowedOutcomes=[dict(a=1)], **S)
        self.assertEqual(cv.litmus_results(lit, [], "s1", "p")[0]["reason"], "not_observed")
        self.assertEqual(cv.litmus_results(lit, [], "s2", "p")[0]["reason"], "stale_snapshot_or_profile")
        both = dict(id="L", allowedOutcomes=[dict(a=1)], forbiddenOutcomes=[dict(a=1)], **S)
        self.assertEqual(cv.litmus_results(both, [dict(id="o", outcome=dict(a=1), **S)], "s1", "p")[0]["reason"], "spec_conflict")


class CoreOwnsJudgement(unittest.TestCase):
    def test_litmus_verdict_comes_from_core(self):
        lit = dict(id="L", allowedOutcomes=[dict(a=1)], **S)
        obs = [dict(id="o", outcome=dict(a=1), **S)]
        self.assertEqual(cv.litmus_results(lit, obs, "s1", "p")[0]["status"], "pass")
        with mock.patch.object(core, "judge_outcome", return_value=dict(status=core.VIOLATION)) as m:
            r = cv.litmus_results(lit, obs, "s1", "p")[0]
        self.assertEqual((m.call_count, r["status"]), (1, "fail"))
        with mock.patch.object(core, "judge_outcome", return_value=dict(status=core.UNKNOWN)):
            self.assertEqual(cv.litmus_results(lit, obs, "s1", "p")[0]["status"], "unknown")

    def test_view_has_no_own_rule_tables(self):
        names = {n.id for n in ast.walk(ast.parse((ROOT / "coherency_view.py").read_text(encoding="utf-8")))
                 if isinstance(n, ast.Name)}
        for forbidden in ("PERMISSIONS", "INVARIANT_KINDS", "BARRIER_KINDS", "check_invariants", "check_operation"):
            self.assertNotIn(forbidden, names)
        src = (ROOT / "coherency_view.py").read_text(encoding="utf-8")
        self.assertIn("coherency_contract.judge_outcome", src)

    def test_view_does_not_judge_line_states(self):
        two_writers = [dict(id=str(i), lineRef="L", agentRef=f"a{i}", stateRef="W", **S) for i in range(2)]
        rows = cv.line_state_table(two_writers, "s1", "p")[0]["rows"]
        self.assertTrue(all(r["status"] == "observed" and "violation" not in str(r) for r in rows))


if __name__ == "__main__":
    unittest.main()
