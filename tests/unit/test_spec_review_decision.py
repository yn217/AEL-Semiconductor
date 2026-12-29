import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import spec_review_decision as d


def ob(kind="extraction_fidelity", digest="D1", priority="P2", target="T1"):
    return d.make_obligation(target, digest, "S1", "P1", "scope", kind, "docs", priority=priority)


class Decision(unittest.TestCase):
    def test_reject_unknown_or_ambiguous_approval_scope(self):
        for scope in (["everything"], ["all", "condition"], ["effect", "effect"], "all", ("condition",)):
            with self.assertRaises(d.DecisionError):
                d.decide(ob(), "approve", expected_version=0, current_digest="D1", approved_scope=scope)

    def test_kinds_actions_entries(self):
        self.assertEqual(len(d.ENTRY_POINTS), 8)
        self.assertEqual(len(d.ACTIONS), 8)
        with self.assertRaises(d.DecisionError):
            d.make_obligation("T", "D", "S", "P", "s", "bogus", "b")
        with self.assertRaises(d.DecisionError):
            d.make_obligation("T", "D", "S", "P", "s", "condition", "")

    def test_approve_records_scope_and_digest(self):
        n = d.decide(ob(), "approve", expected_version=0, current_digest="D1", approved_scope=["condition", "effect"])
        self.assertEqual((n["state"], n["approvedDigest"], n["version"]), ("approved", "D1", 1))

    def test_reason_required(self):
        for a in ("reject", "hold", "out_of_scope_candidate"):
            with self.assertRaises(d.DecisionError) as c:
                d.decide(ob(), a, expected_version=0, current_digest="D1")
            self.assertEqual(c.exception.code, "reason_required")
        self.assertEqual(d.decide(ob(), "hold", expected_version=0, current_digest="D1", reason="x")["state"], "on_hold")

    def test_partial_approval_not_whole(self):  # T17
        with self.assertRaises(d.DecisionError) as c:
            d.decide(ob(), "approve", expected_version=0, current_digest="D1", approved_scope=["condition"])
        self.assertEqual(c.exception.code, "partial_not_whole")
        with self.assertRaises(d.DecisionError):
            d.decide(ob(), "approve", expected_version=0, current_digest="D1")

    def test_cas_and_stale_and_idempotency(self):  # T29/T30
        o = ob()
        with self.assertRaises(d.DecisionError) as c:
            d.decide(o, "approve", expected_version=3, current_digest="D1", approved_scope=["all"])
        self.assertEqual(c.exception.code, "version_conflict")
        with self.assertRaises(d.DecisionError) as c:
            d.decide(o, "approve", expected_version=0, current_digest="D2", approved_scope=["all"])
        self.assertEqual(c.exception.code, "stale_target")
        applied = {}
        a = d.decide(o, "approve", expected_version=0, current_digest="D1", approved_scope=["all"],
                     idempotency_key="k", applied=applied)
        b = d.decide(o, "approve", expected_version=0, current_digest="D1", approved_scope=["all"],
                     idempotency_key="k", applied=applied)
        self.assertEqual((a, a["version"]), (b, 1))

    def test_ai_not_initial_approval(self):  # T25
        with self.assertRaises(d.DecisionError):
            d.decide(ob(), "approve", expected_version=0, current_digest="D1", approved_scope=["all"], ai_default=True)
        r = d.ai_comparison([{"verdict": "ok"}, {"verdict": "ok"}], independence_known=False)
        self.assertTrue(r["agree"])
        self.assertEqual((r["approval"], r["independence"], r["initialApprovalValue"]), ("pending_human", "unknown", None))

    def test_old_approval_expires(self):  # RV11
        a = d.decide(ob(), "approve", expected_version=0, current_digest="D1", approved_scope=["all"])
        self.assertEqual(d.invalidate_on_change([a], {"D1"})[0]["state"], "expired")
        self.assertEqual(d.invalidate_on_change([a], {"D9"})[0]["state"], "approved")

    def test_aggregate_expected_set(self):  # T15/T16
        o1 = d.decide(ob(target="A"), "approve", expected_version=0, current_digest="D1", approved_scope=["all"])
        o2 = ob(target="B")
        ids = [o1["id"], o2["id"], "RO-missing"]
        g = d.aggregate(ids, [o1, o2], source_fully_analyzed=False, ai_finding_count=1)
        self.assertEqual((g["denominator"], g["counts"]["unprocessed"], g["counts"]["pending"]), (3, 1, 1))
        self.assertTrue(g["provisionalDenominator"])
        self.assertFalse(g["complete"])
        rejected = d.decide(o2, "reject", expected_version=0, current_digest="D1", reason="wrong")
        self.assertFalse(d.aggregate([o1["id"], o2["id"]], [o1, rejected])["complete"])
        self.assertFalse(d.aggregate([], [])["complete"])
        with self.assertRaises(d.DecisionError):
            d.aggregate([o1["id"]], [o1, o1])

    def test_queue_order_no_drop_and_next(self):
        q = [ob(target="A", priority="P3"), ob(target="B", priority="P0")]
        self.assertEqual(len(d.queue_order(q, "priority")), 2)
        self.assertEqual(d.queue_order(q, "priority")[0]["priority"], "P0")
        self.assertEqual(d.next_target(q, q[0]["id"]), q[1]["id"])
        self.assertIsNone(d.next_target(q, q[1]["id"]))

    def test_group_approval(self):  # T33/T34
        eq = {k: True for k in d.EQUIVALENCE_KEYS}
        items = [{"id": "a", "flags": []}, {"id": "b", "flags": ["conflict"]}]
        p = d.group_approval_preview(items, eq)
        self.assertEqual((p["approvable"], p["excluded"]), (["a"], ["b"]))
        p = d.group_approval_preview(items, dict(eq, clockReset=False))
        self.assertFalse(p["allowed"])
        self.assertFalse(d.sampling_result(["a"], {"ok": 1})["populationApproved"])

    def test_misc_rules(self):
        self.assertFalse(d.negative_determination({"unsearched": ["ch3"]})["finalizable"])  # T19/RV10
        self.assertFalse(d.negative_determination(None)["finalizable"])
        self.assertTrue(d.negative_determination({"unsearched": []})["finalizable"])
        refs = {"a": {"to": "b"}, "b": {"to": "a"}, "c": {"to": "d"}, "d": {"to": None}, "e": {"to": "d", "expired": True}}
        self.assertEqual(d.reference_chain(refs, "a")["status"], "cyclic")  # T23
        self.assertEqual(d.reference_chain(refs, "c")["status"], "resolved")
        self.assertEqual(d.reference_chain(refs, "e")["status"], "expired")
        self.assertEqual(d.reference_chain(refs, "zz")["status"], "unresolved")
        self.assertEqual([d.table_cell_kind(c) for c in ("", "0", "x", "3")], ["blank", "zero", "dont_care", "value"])  # T22
        self.assertFalse(d.shortcut_enabled(composing=True, command="n", existing_commands=()))  # T35
        self.assertFalse(d.shortcut_enabled(composing=False, command="n", existing_commands=("n",)))
        self.assertTrue(d.shortcut_enabled(composing=False, command="j", existing_commands=("n",)))
        v = d.view_for_source_first("conflict", True)  # T26
        self.assertIsNone(v["aiConclusion"])
        r = d.ai_results_for([{"snapshotId": "S1", "targetDigest": "D1"}, {"snapshotId": "S0", "targetDigest": "D1"}], "S1", "D1")
        self.assertEqual((len(r["current"]), len(r["isolated"])), (1, 1))  # T28

    def test_filter_removal_and_resume(self):  # T31/T32/T39
        o = d.decide(ob(), "approve", expected_version=0, current_digest="D1", approved_scope=["all"])
        n = d.filter_removal_notice(o, {"states": ["pending"]})
        self.assertTrue(n["removedFromFilter"])
        self.assertEqual(n["returnTo"], o["id"])
        h = d.decide(ob(target="H"), "hold", expected_version=0, current_digest="D1", reason="r")
        self.assertEqual(d.resume_state([o, h, ob(target="N")], o["id"])["heldQueue"], [h["id"]])


if __name__ == "__main__":
    unittest.main()
