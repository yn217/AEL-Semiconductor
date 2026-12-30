import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import selection_context as sc


def sel(kind="Requirement", sid="REQ-1", scope=None, rev=1, **kw):
    return sc.make_selection(kind, sid, scope or {"module": "fifo"}, rev, **kw)


def store():
    return sc.SelectionStore("P", "S1", "prof")


class Kinds(unittest.TestCase):  # SEL-T01-19, T22, T23
    def test_old_reply_cannot_consume_reused_request_id(self):
        s = store()
        s.select("e1", "A", sel(), "click")
        old = s.request_relations("r")
        with self.assertRaises(sc.SelectionError):
            s.request_relations("r")
        s.select("e2", "B", sel(sid="REQ-2"), "click")
        new = s.request_relations("r")
        self.assertIsNone(s.accept_relations("r", old["contextRevision"], [], "complete"))
        self.assertIsNotNone(s.accept_relations("r", new["contextRevision"], [], "complete"))

    def test_composite_identity_is_scoped_and_canonical(self):
        scope = dict(projectId="P", snapshotId="S", profileId="F",
                     assignments=[dict(signalId="b", value=1), dict(signalId="a", value=0)])
        a = sc.make_composite_selection("ConditionSet", scope, 1)
        b = sc.make_composite_selection("ConditionSet", dict(scope, assignments=scope["assignments"][::-1]), 1)
        self.assertEqual(a["stableId"], b["stableId"])
        self.assertNotEqual(a["stableId"], sc.make_composite_selection("ConditionSet", scope, 2)["stableId"])
        with self.assertRaises(sc.SelectionError):
            sc.make_composite_selection("ConditionSet", dict(scope, assignments=scope["assignments"] * 2), 1)
        with self.assertRaises(sc.SelectionError):
            sc.make_selection("ConditionSet", "forged", scope, 1)

    def test_comparison_keeps_endpoint_order_and_scope(self):
        endpoint = dict(snapshotId="S", profileId="F", instanceId="top.u", domain="clk", stableId="a")
        other = dict(endpoint, profileId="G")
        scope = dict(projectId="P", snapshotId="S", profileId="F", endpoints=[endpoint, other])
        a = sc.make_composite_selection("ComparisonSet", scope, "r1")
        b = sc.make_composite_selection("ComparisonSet", dict(scope, endpoints=[other, endpoint]), "r1")
        self.assertNotEqual(a["stableId"], b["stableId"])
        with self.assertRaises(sc.SelectionError):
            sc.make_composite_selection("ComparisonSet", dict(scope, endpoints=[endpoint, endpoint]), "r1")

    def test_every_kind(self):
        for k in sc.KINDS:
            self.assertEqual(sel(k)["kind"], k)
        self.assertEqual(len(sc.KINDS), 18)

    def test_bad(self):
        with self.assertRaises(sc.SelectionError):
            sel("Bogus")
        with self.assertRaises(sc.SelectionError):
            sc.make_selection("Signal", "", {"m": 1}, 1)

    def test_states_distinct(self):
        for st in sc.SELECTION_STATES:
            if st != "selected":
                self.assertEqual(sc.make_selection("Signal", None, None, 1, state=st)["state"], st)

    def test_module_vs_instance(self):
        a = sel("RTLAnchor", "A", {"module": "fifo"})
        b = sel("RTLAnchor", "A", {"module": "fifo", "instance": "top.u0"})
        self.assertFalse(sc.same_target(a, b))


class Select(unittest.TestCase):
    def test_multi_and_hover(self):  # T20, T21
        s = store()
        s.select("e1", "p1", sel(), "click")
        s.select("e2", "p1", sel(sid="REQ-2"), "click", multi=True)
        self.assertEqual(len(s.ctx["relatedSelections"]), 1)
        rev = s.ctx["selectionRevision"]
        s.hover_target(sel(sid="X"))
        self.assertEqual(s.ctx["selectionRevision"], rev)
        self.assertEqual(s.ctx["primarySelection"]["stableId"], "REQ-1")

    def test_loop_and_derived(self):  # T30
        s = store()
        self.assertIsNotNone(s.select("e1", "p1", sel(), "click"))
        self.assertIsNone(s.select("e1", "p2", sel(), "click"))
        with self.assertRaises(sc.SelectionError):
            s.select("e2", "p2", sel(), "derived")

    def test_aba(self):  # T31
        s = store()
        s.select("e1", "A", sel(), "click")
        r1 = s.request_relations("r1")
        s.select("e2", "B", sel(sid="REQ-2"), "click")
        self.assertIsNone(s.accept_relations("r1", r1["contextRevision"], [], "complete"))
        r2 = s.request_relations("r2")
        out = s.accept_relations("r2", r2["contextRevision"], [{"id": 1}, {"id": 2, "status": "approved"}], "partial")
        self.assertEqual([r["status"] for r in out["relations"]], ["candidate", "approved"])
        self.assertTrue(out["unexplored"])


class Sync(unittest.TestCase):
    def test_s01_no_scroll(self):  # T25
        s = store()
        self.assertEqual(s.pane_action("x", "a1", "click")["action"], "highlight")

    def test_s02_scroll_and_pin(self):  # T24, T26
        s = store()
        s.set_modes(["S01", "S02"])
        self.assertEqual(s.pane_action("x", "a1", "click")["action"], "scroll")
        s.pin("x", "keep")
        r = s.pane_action("x", "a1", "click")
        self.assertEqual((r["action"], r["anchor"], r["candidate"]), ("badge", "keep", "a1"))

    def test_reveal_explicit(self):
        self.assertEqual(store().pane_action("x", "a1", "derived", explicit_reveal=True)["action"], "scroll")

    def test_independent(self):
        s = store()
        s.set_modes(["S05"])
        self.assertEqual(s.pane_action("x", "a1", "click")["action"], "none")
        with self.assertRaises(sc.SelectionError):
            s.set_modes(["S05", "S01"])

    def test_ai_focus(self):  # T32
        s = store()
        s.set_modes(["S02"])
        self.assertEqual(s.pane_action("x", "a1", "ai-complete")["action"], "none")

    def test_time(self):  # T27, T28
        s = store()
        a = dict(runId="R", domain="clk_a", timebase="ns", phase="sample", cycle=5)
        self.assertEqual(s.sync_time(a, a)["status"], "off")
        s.set_modes(["S03"])
        self.assertEqual(s.sync_time(a, a)["cycle"], 5)
        self.assertEqual(s.sync_time(a, dict(a, domain="clk_b"))["reason"], "clock-or-timebase-mismatch")
        self.assertEqual(s.sync_time(a, dict(a, runId="R2"))["reason"], "different-run")
        self.assertEqual(s.sync_time(a, dict(a, phase="drive"))["status"], "unsupported")
        self.assertEqual(s.sync_time(a, dict(a, phase=None))["reason"], "invalid-time-endpoint")
        self.assertEqual(s.sync_time(dict(a, cycle=-1), a)["reason"], "invalid-time-endpoint")

    def test_condition(self):  # T29
        s = store()
        s.set_modes(["S04"])
        self.assertEqual(s.sync_condition({"Full": 1}, "other")["reason"], "profile-mismatch")
        self.assertEqual(s.sync_condition({"Full": 1}, "prof")["status"], "synced")

    def test_cross_domain_requires_exact_reviewed_conversion(self):
        s = store()
        s.set_modes(["S03"])
        source = dict(runId="R", domain="a", timebase="a-cycle", phase="sample", cycle=4)
        target = dict(runId="R", domain="b", timebase="b-cycle", phase="sample")
        conversion = dict(reviewed=True, evidenceRef="clock-map", scale="2", offset="1",
                          maxError="0", tolerance="0",
                          source={k: source[k] for k in ("domain", "timebase", "phase")},
                          target={k: target[k] for k in ("domain", "timebase", "phase")})
        self.assertEqual(s.sync_time(source, target, conversion)["cycle"], 9)
        self.assertEqual(s.sync_time(source, target, dict(conversion, reviewed=False))["status"], "unsupported")
        self.assertEqual(s.sync_time(source, target, dict(conversion, maxError="1"))["status"], "unsupported")
        self.assertEqual(s.sync_time(source, dict(target, phase=None), conversion)["status"], "unsupported")

    def test_draft_kept(self):  # T37
        s = store()
        s.save_draft("d", {"cond": "Full=1"})
        s.select("e1", "p", sel(), "click")
        s.select("e2", "p", sel(sid="R2"), "click")
        self.assertTrue(s.has_unsaved_draft("d"))

    def test_edges(self):  # T33, T34
        eps = [dict(id=i, direction="above" if i < 3 else "below") for i in range(6)]
        r = sc.edge_summary(eps, {0, 5})
        self.assertEqual((r["above"], r["below"], r["hiddenCount"]), (2, 2, 4))
        eps[5]["status"] = "approved"
        clipped = sc.edge_summary(eps, {0, 5}, limit=1)
        self.assertEqual(clipped["clippedVisibleCount"], 1)
        self.assertEqual(sum(clipped["hiddenByStatus"].values()), clipped["hiddenCount"])
        self.assertEqual(clipped["hiddenByStatus"]["approved"], 1)


class Restore(unittest.TestCase):
    def env(self, **kw):
        base = dict(permitted=True, current=dict(projectId="P", snapshotId="S1", profileId="prof"),
                    snapshots={"S1": dict(targets={"REQ-1"}, lineage={"REQ-9": ["REQ-10", "REQ-11"]})},
                    profiles={"prof"})
        return dict(base, **kw)

    def manifest(self, sid="REQ-1"):
        s = store()
        s.select("e", "p", sel(sid=sid), "click")
        s.set_pane_state("spec", scrollAnchor="ANC-1", offset=12, zoom=1.0)
        s.pin("rtl", "L10")
        return sc.dump_manifest(sc.build_manifest(s))

    def test_roundtrip(self):  # T38
        r = sc.restore(self.manifest(), self.env())
        self.assertEqual(r["state"], "restored")
        self.assertEqual(r["steps"], list(sc.RESTORE_ORDER))
        self.assertEqual(r["store"].panes["spec"]["scrollAnchor"], "ANC-1")
        self.assertEqual(r["store"].pins, {"rtl": "L10"})

    def test_corrupt(self):  # T41
        for bad in ("{", "[]", json.dumps({"schemaVersion": 99})):
            r = sc.restore(bad, self.env())
            self.assertEqual(r["state"], "initial")
            self.assertIn("corrupt", r["notice"])

    def test_permission(self):  # T39
        self.assertEqual(sc.restore(self.manifest(), self.env(permitted=False))["state"], "forbidden")
        self.assertEqual(sc.restore("{", self.env(permitted=False)), dict(state="forbidden", steps=[]))
        self.assertEqual(sc.deep_link({"projectId": "P"}, {"permitted": False})["state"], "forbidden")
        with self.assertRaises(sc.SelectionError):
            sc.deep_link({"sourceText": "x"}, {"permitted": True})

    def test_draft_restore_requires_exact_authorized_target_revision(self):
        manifest = json.loads(self.manifest())
        manifest["draftRefs"] = ["draft-ok", "draft-stale", "draft-other"]
        draft = dict(projectId="P", snapshotId="S1", profileId="prof", targetId="REQ-1", revision=1, value="draft")
        env = self.env(draftRegistry={"draft-ok": draft, "draft-stale": dict(draft, revision=2),
                                     "draft-other": dict(draft, profileId="other")})
        result = sc.restore(json.dumps(manifest), env)
        self.assertEqual(result["store"].drafts, {"draft-ok": "draft"})
        self.assertEqual(result["unresolvedDraftRefs"], ["draft-stale", "draft-other"])
        self.assertEqual(sc.build_manifest(result["store"])["draftRefs"], ["draft-ok"])

    def test_restore_rejects_foreign_scope_and_stale_target_revision(self):
        manifest = json.loads(self.manifest())
        env = self.env()
        env["snapshots"]["S1"]["targetRevisions"] = {"REQ-1": 2}
        self.assertEqual(sc.restore(json.dumps(manifest), env)["state"], "unresolved")
        manifest["primarySelection"]["revision"] = 2
        manifest["primarySelection"]["scope"]["projectId"] = "OTHER"
        result = sc.restore(json.dumps(manifest), env)
        self.assertEqual(result["state"], "unresolved")
        self.assertIsNone(result["store"].ctx["primarySelection"])

    def test_lineage(self):  # T40
        r = sc.restore(self.manifest("REQ-9"), self.env())
        self.assertEqual(r["state"], "unresolved")
        self.assertEqual(r["lineageCandidates"], ["REQ-10", "REQ-11"])
        self.assertFalse(r["autoApproved"])
        self.assertIsNone(r["store"].ctx["primarySelection"])

    def test_secret(self):
        s = store()
        m = sc.build_manifest(s)
        m["panes"]["x"] = {"credential": "abc"}
        with self.assertRaises(sc.SelectionError):
            sc.dump_manifest(m)

    def test_restore_rejects_bad_shape_and_filters_related_targets(self):
        m = json.loads(self.manifest())
        bad = dict(m, panes=[])
        self.assertEqual(sc.restore(json.dumps(bad), self.env())["state"], "initial")
        bad = dict(m, modes=["S05", "S02"])
        self.assertEqual(sc.restore(json.dumps(bad), self.env())["state"], "initial")
        m["relatedSelections"] = [sel(sid="PRIVATE")]
        r = sc.restore(json.dumps(m), self.env())
        self.assertEqual(r["state"], "unresolved")
        self.assertEqual(r["store"].ctx["relatedSelections"], [])
        m["panes"]["spec"]["ApiKey"] = "secret"
        self.assertEqual(sc.restore(json.dumps(m), self.env())["state"], "initial")


if __name__ == "__main__":
    unittest.main()
