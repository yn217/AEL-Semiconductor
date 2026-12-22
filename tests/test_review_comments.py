"""docs/76 6.2 comment thread operations; run with: python tests/test_review_comments.py"""
import subprocess, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
import review_comments as rc
from reviews import Conflict


def thread():
    return rc.create_thread("T1", "SNAP-1", "P", ["ANC-1"], ["REQ-1"], "alice", "first", now="t0")


class Tests(unittest.TestCase):
    def test_create_requires_anchor_and_body(self):
        with self.assertRaises(ValueError): rc.create_thread("T", "S", "P", [], [], "a", "x")
        with self.assertRaises(ValueError): rc.create_thread("T", "S", "P", ["A"], [], "a", " ")
        self.assertEqual(thread()["status"], "open")

    def test_reply_and_revision_conflict(self):
        t = thread(); t2 = rc.reply(t, 1, "bob", "re", reply_to="T1-C1")
        self.assertEqual((t2["revision"], len(t2["comments"]), len(t["comments"])), (2, 2, 1))
        with self.assertRaises(Conflict): rc.reply(t2, 1, "bob", "late")
        with self.assertRaises(ValueError): rc.reply(t2, 2, "bob", "x", reply_to="nope")

    def test_resolve_needs_reason_and_reopen_keeps_history(self):
        t = thread()
        with self.assertRaises(ValueError): rc.resolve(t, 1, "a", "  ")
        r = rc.resolve(t, 1, "a", "fixed"); self.assertEqual(r["status"], "resolved")
        with self.assertRaises(ValueError): rc.resolve(r, 2, "a", "again")
        o = rc.reopen(r, 2, "b")
        self.assertEqual(o["status"], "reopened")
        self.assertEqual([h["event"] for h in o["historyRefs"]], ["create", "resolve", "reopen"])
        with self.assertRaises(ValueError): rc.reopen(t, 1, "a")

    def test_resolve_has_no_approval_fields(self):
        self.assertFalse({"decision", "approved", "reviewState"} & set(rc.resolve(thread(), 1, "a", "ok")))

    def test_edit_preserves_old_body(self):
        t = thread(); e = rc.edit_comment(t, 1, "alice", "T1-C1", "second", now="t1")
        self.assertEqual(e["comments"][0]["body"], "second")
        self.assertEqual(t["comments"][0]["body"], "first")
        self.assertEqual(e["historyRefs"][-1]["previousBody"], "first")
        with self.assertRaises(PermissionError): rc.edit_comment(t, 1, "mallory", "T1-C1", "x")
        with self.assertRaises(Conflict): rc.edit_comment(e, 1, "alice", "T1-C1", "x")

    def test_snapshot_change_does_not_move_anchor(self):
        t = thread()
        same, p = rc.mark_snapshot_change(t, "SNAP-1"); self.assertIs(same, t); self.assertEqual(p, [])
        s, p = rc.mark_snapshot_change(t, "SNAP-2")
        self.assertEqual((s["status"], s["anchorRefs"], p[0]["status"]), ("stale", ["ANC-1"], "unknown"))
        s, p = rc.mark_snapshot_change(t, "SNAP-2", {"ANC-1": [{"span": [3, 4], "diff": "+x"}]})
        self.assertEqual(p[0]["status"], "candidates")
        self.assertEqual(s["anchorRefs"], ["ANC-1"])
        moved = rc.accept_reanchor(s, s["revision"], "alice", "ANC-1", "ANC-9")
        self.assertEqual(moved["anchorRefs"], ["ANC-9"])
        with self.assertRaises(ValueError): rc.accept_reanchor(s, s["revision"], "a", "ANC-X", "ANC-9")

    def test_client_logic(self):
        script = ("import {postOutcome,anchorView} from './viewer/features/gap-review/review-comments.mjs';"
                  "const a=postOutcome('typed',{status:409,ok:false}),b=postOutcome('typed',{status:200,ok:true}),"
                  "c=postOutcome('typed',{status:500,ok:false}),"
                  "v=anchorView({baseSnapshotId:'S1',anchorRefs:['A']},'S2');"
                  "console.log(JSON.stringify([a.action,a.draft,b.draft,c.keepDraft,v[0].state]))")
        out = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT,
                             capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(out, '["reload","typed","",true,"unknown"]')


if __name__ == "__main__":
    unittest.main()
