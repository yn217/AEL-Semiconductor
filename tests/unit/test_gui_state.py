"""GUI-025 (#667) state core tests: ST-T25/26/27/28/29/30/32/33/34/35/36/37/38/39/43/44/45/47/57."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import gui_state as g


def key(target, snap="s1"):
    return g.query_key("p", snap, "prof", "i", target, (0, 10), "a1", "scope1")


class Q(unittest.TestCase):
    def test_t26_a_b_a_first_answer_not_applied(self):
        q = g.QueryStore()
        a1 = q.begin("p1", key("A"), 1, 1)
        q.begin("p1", key("B"), 1, 2)
        a2 = q.begin("p1", key("A"), 1, 3)
        self.assertEqual(q.resolve("p1", a1, "ok", "old", 1, 3), "stale")
        self.assertEqual(q.view("p1")["status"], "loading")
        self.assertEqual(q.resolve("p1", a2, "ok", "new", 1, 3), "applied")
        self.assertEqual(q.view("p1")["data"], "new")

    def test_t27_reversed_order(self):
        q = g.QueryStore()
        a = q.begin("p", key("A"), 1, 1)
        b = q.begin("p", key("B"), 1, 2)
        self.assertEqual(q.resolve("p", b, "ok", "B", 1, 2), "applied")
        self.assertEqual(q.resolve("p", a, "ok", "A", 1, 2), "stale")
        self.assertEqual(q.view("p")["data"], "B")

    def test_t28_context_change_rejects_late(self):
        q = g.QueryStore()
        a = q.begin("p", key("A"), 1, 1)
        self.assertEqual(q.resolve("p", a, "ok", "x", 2, 1), "stale")

    def test_t29_statuses_distinct(self):
        q = g.QueryStore()
        for st in ("partial", "empty", "unanalyzed", "failed", "cancelled", "expired"):
            r = q.begin("p", key(st), 1, 1)
            q.resolve("p", r, st, "d", 1, 1)
            self.assertEqual(q.view("p")["status"], st)
        with self.assertRaises(ValueError):
            q.resolve("p", q.begin("p", key("z"), 1, 1), "done", None, 1, 1)

    def test_t30_pane_failure_isolated(self):
        q = g.QueryStore()
        q.resolve("left", q.begin("left", key("A"), 1, 1), "ok", "L", 1, 1)
        q.resolve("right", q.begin("right", key("A"), 1, 1), "failed", None, 1, 1)
        self.assertEqual(q.view("left")["data"], "L")

    def test_t32_revoke_clears_cache(self):
        q = g.QueryStore()
        q.resolve("p", q.begin("p", key("A"), 1, 1), "ok", "secret", 1, 1)
        q.revoke("scope1")
        self.assertEqual(q.view("p"), {"key": key("A"), "status": "expired", "data": None})
        self.assertEqual(q.panes["p"]["cache"], {})

    def test_t57_cache_bounded(self):
        q = g.QueryStore(max_cache=3)
        for i in range(10):
            q.resolve("p", q.begin("p", key(i), 1, 1), "ok", i, 1, 1)
        self.assertEqual(len(q.panes["p"]["cache"]), 3)

    def test_abandoned_requests_are_bounded_and_cannot_apply(self):
        q = g.QueryStore(max_cache=3)
        first = q.begin("p", key("A"), 1, 1)
        for i in range(20):
            q.begin("p", key(i), 1, i + 2)
        self.assertLessEqual(len(q.panes["p"]["requests"]), 3)
        self.assertLessEqual(len(q.panes["p"]["latest"]), 3)
        self.assertEqual(q.resolve("p", first, "ok", "late", 1, 1), "stale")
        old = q.begin("p", key("A"), 1, 30)
        new = q.begin("p", key("A"), 1, 31)
        self.assertEqual(q.resolve("p", old, "ok", "old", 1, 31), "stale")
        self.assertEqual(q.resolve("p", new, "ok", "new", 1, 31), "applied")

    def test_revocation_rejects_inflight_response(self):
        q = g.QueryStore()
        rid = q.begin("p", key("A"), 1, 1)
        q.revoke("scope1")
        self.assertEqual(q.resolve("p", rid, "ok", "secret", 1, 1), "stale")
        self.assertIsNone(q.view("p")["data"])
        self.assertEqual(q.panes["p"]["cache"], {})

    def test_t25_reflect_keeps_primary(self):
        s = g.SelectionStore()
        rev = s.select("A", ["B"])
        self.assertEqual(s.reflect(["C"]), rev)
        self.assertEqual(s.primary, "A")


class FakeBackend:
    def __init__(self):
        self.digest, self.fields, self.writes, self.fail = "d1", {"t": "base"}, 0, False

    def current(self, target):
        return {"digest": self.digest, "fields": dict(self.fields)}

    def write(self, target, fields, base):
        if self.fail:
            raise IOError("lost")
        self.writes += 1
        self.fields, self.digest = dict(fields), f"d{self.writes + 1}"
        return self.digest


class D(unittest.TestCase):
    def test_lost_success_requires_receipt_before_any_resend(self):
        class LostReply(FakeBackend):
            def write_idempotent(self, target, fields, base, key):
                self.receipt = {"state": "COMMITTED", "digest": super().write(target, fields, base)}
                raise IOError("response lost")

            def commit_status(self, key):
                return self.receipt

        backend = LostReply()
        self.s.edit("dr", "t", "mine")
        self.assertEqual(self.s.commit("dr", "k", backend)["state"], "ERROR")
        self.assertEqual(self.s.commit("dr", "other", backend)["commitKey"], "k")
        self.s.edit("dr", "t", "new edit")
        self.assertEqual(self.s.recover_commit("k", backend)["state"], "COMMITTED")
        self.assertEqual(backend.writes, 1)
        self.assertTrue(self.s.drafts["dr"]["dirty"])
        self.assertEqual(self.s.drafts["dr"]["base"], {"t": "mine"})

    def test_unknown_receipt_blocks_retry_until_terminal_status(self):
        self.s.edit("dr", "t", "mine")
        self.b.fail = True
        self.s.commit("dr", "k", self.b)
        self.assertEqual(self.s.recover_commit("k", self.b)["state"], "UNKNOWN")
        self.b.fail = False
        self.assertEqual(self.s.commit("dr", "k", self.b)["state"], "ERROR")
        self.b.commit_status = lambda key: {"state": "NOT_COMMITTED"}
        self.assertEqual(self.s.recover_commit("k", self.b)["state"], "NOT_COMMITTED")
        self.assertEqual(self.s.commit("dr", "k", self.b)["state"], "COMMITTED")
        self.assertEqual(self.b.writes, 1)

    def test_idempotency_key_cannot_be_reused_for_other_payload(self):
        self.s.edit("dr", "t", "x")
        self.s.commit("dr", "k", self.b)
        self.s.edit("dr", "t", "y")
        with self.assertRaises(ValueError):
            self.s.commit("dr", "k", self.b)
        self.assertEqual(self.b.writes, 1)

    def setUp(self):
        self.s, self.b = g.DraftStore(), FakeBackend()
        self.s.create("dr", "T", "d1", {"t": "base"})

    def test_t33_t34_autosave_excludes_ime(self):
        self.s.edit("dr", "t", "かな", composing=True)
        self.assertEqual(self.s.autosave_payload("dr")["fields"], {"t": "base"})
        self.assertFalse(self.s.drafts["dr"]["dirty"])
        self.s.edit("dr", "t", "仮名")
        self.assertEqual(self.s.autosave_payload("dr")["fields"], {"t": "仮名"})

    def test_t39_undo_redo(self):
        self.s.edit("dr", "t", "x")
        self.s.undo("dr")
        self.assertFalse(self.s.drafts["dr"]["dirty"])
        self.s.redo("dr")
        self.assertEqual(self.s.drafts["dr"]["fields"], {"t": "x"})

    def test_t35_t36_commit_and_idempotent(self):
        self.s.edit("dr", "t", "x")
        self.assertEqual(self.s.commit("dr", "k1", self.b)["state"], "COMMITTED")
        self.s.commit("dr", "k1", self.b)
        self.assertEqual(self.b.writes, 1)
        self.assertFalse(self.s.drafts["dr"]["dirty"])

    def test_t38_conflict_three_way_keeps_draft(self):
        self.s.edit("dr", "t", "mine")
        self.b.digest, self.b.fields = "d9", {"t": "theirs"}
        r = self.s.commit("dr", "k", self.b)
        self.assertEqual((r["state"], r["threeWay"]),
                         ("CONFLICT", {"base": {"t": "base"}, "local": {"t": "mine"}, "current": {"t": "theirs"}}))
        self.assertEqual(self.b.writes, 0)
        self.assertEqual(self.s.drafts["dr"]["fields"], {"t": "mine"})
        self.s.reapply("dr", {"digest": "d9", "fields": {"t": "theirs"}})
        self.assertEqual(self.s.commit("dr", "k2", self.b)["state"], "COMMITTED")

    def test_t37_error_keeps_dirty(self):
        self.s.edit("dr", "t", "x")
        self.b.fail = True
        r = self.s.commit("dr", "k", self.b)
        self.assertEqual((r["state"], r["retry"]), ("ERROR", "query-commit-state-first"))
        self.assertTrue(self.s.drafts["dr"]["dirty"])


class M(unittest.TestCase):
    AUTH = {"authenticated": True, "allowed_projects": {"p"}}
    CUR = {"snapshots": {"s1"}, "targets": {"A"}, "lineage": {"OLD": ["A"]}}

    def man(self, **kw):
        return g.build_manifest("p", "s1", "prof", "i", **kw)

    def test_restore_ok(self):
        r = g.restore_manifest(self.man(primarySelection="A", scroll={"anchor": "REQ-1"}), self.AUTH, self.CUR)
        self.assertTrue(r["restored"] and r["reason"] is None)

    def test_t43_corrupt_and_unknown_version(self):
        self.assertEqual(g.restore_manifest("x", self.AUTH, self.CUR)["reason"], "corrupt")
        m = self.man()
        m["schemaVersion"] = 99
        self.assertEqual(g.restore_manifest(m, self.AUTH, self.CUR)["reason"], "unknown-schema-version")

    def test_t44_t45_deleted_target_offers_lineage_only(self):
        r = g.restore_manifest(self.man(primarySelection="OLD"), self.AUTH, self.CUR)
        self.assertEqual((r["manifest"]["primarySelection"], r["reason"], r["candidates"]),
                         (None, "target-missing", ["A"]))

    def test_permission_and_snapshot(self):
        none = {"authenticated": True, "allowed_projects": set()}
        self.assertEqual(g.restore_manifest(self.man(), none, self.CUR)["reason"], "permission")
        self.assertEqual(g.restore_manifest(self.man(), self.AUTH, {"snapshots": set(), "targets": set()})["reason"],
                         "snapshot-gone")
        self.assertEqual(g.restore_manifest(self.man(), {}, self.CUR)["reason"], "unauthenticated")

    def test_t47_no_secret_content(self):
        with self.assertRaises(ValueError):
            self.man(pane={"rtlText": "module"})
        with self.assertRaises(ValueError):
            g.safe_url_params({"q": "a b; select"})
        self.assertEqual(g.safe_url_params({"snapshot": "s1"}), "snapshot=s1")

    def test_malformed_manifest_and_url_keys_are_rejected(self):
        for field, value in (("project", []), ("snapshot", {}), ("primarySelection", []),
                             ("primarySelection", "source text")):
            m = self.man()
            m[field] = value
            self.assertEqual(g.restore_manifest(m, self.AUTH, self.CUR)["reason"], "corrupt")
        with self.assertRaises(ValueError):
            self.man(panes=({"source": "private"},))
        for key in ("x&token", "x=bad", "x\n", 7):
            with self.assertRaises(ValueError):
                g.safe_url_params({key: "id"})


if __name__ == "__main__":
    unittest.main()
