import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import coherency_view as cv

S = dict(snapshot="s1", profile="p")


class ViewTests(unittest.TestCase):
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
        t = cv.line_state_table([dict(id="a", lineRef="L0", agentRef="A0", snapshot="s0", profile="p"),
                                 dict(id="b", agentRef="A0", **S)], "s1", "p")
        self.assertEqual(t[0]["rows"][0]["reason"], "stale_snapshot_or_profile")
        self.assertEqual(t[1]["rows"][0]["reason"], "ref_missing")

    def test_timeline_order_and_unordered(self):
        ops = [dict(id="2", kind="evict", lineRef="L0", requesterRef="A0", time=5, **S),
               dict(id="1", kind="write", lineRef="L0", requesterRef="A0", time=1, **S),
               dict(id="3", kind="snoop", lineRef="L0", requesterRef="A0", **S),
               dict(id="4", kind="read", lineRef="L0", requesterRef="A0", time=2, profile="q", snapshot="s1")]
        a = cv.agent_timeline(ops, "s1", "p")[0]
        self.assertEqual([e["recordId"] for e in a["ordered"]], ["1", "2"])
        self.assertEqual({e["recordId"]: e["reason"] for e in a["unordered"]},
                         {"3": "time_missing", "4": "stale_snapshot_or_profile"})

    def test_litmus(self):
        lit = dict(id="LT", allowedOutcomes=[dict(r0=1, r1=1)], forbiddenOutcomes=[dict(r0=0, r1=0)], **S)
        obs = [dict(id="o1", outcome=dict(r1=1, r0=1), **S), dict(id="o2", outcome=dict(r0=0, r1=0), **S),
               dict(id="o3", outcome=dict(r0=1, r1=0), **S), dict(id="o4", outcome=dict(r0=1, r1=1), snapshot="s0", profile="p")]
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


if __name__ == "__main__":
    unittest.main()
