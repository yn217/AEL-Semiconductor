from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import ai_spec_authoring as a


def full(key, **over):
    items = {n: {"status": "confirmed", "sourceUnitRefs": ["su1"]} for n in a.CHAPTER_TEMPLATE[key]}
    items.update(over)
    return {"items": items}


class ChapterTemplateTest(unittest.TestCase):
    def test_nine_chapters_with_required_items(self):
        self.assertEqual(len(a.CHAPTER_TEMPLATE), 9)
        self.assertEqual(a.CHAPTER_TEMPLATE["interaction"], ("同時", "順序", "重複", "優先", "同一/異資源"))

    def test_all_confirmed_chapter(self):
        self.assertEqual(a.judge_chapter("scope", full("scope"))["state"], "confirmed")

    def test_existing_empty_chapter_not_confirmed(self):
        r = a.judge_chapter("scope", {"items": {}})
        self.assertEqual(r["state"], "unknown")
        self.assertTrue(all(i["status"] == "unknown" for i in r["items"].values()))

    def test_confirmed_without_source_is_invalid(self):
        r = a.judge_chapter("scope", full("scope", **{"前提": {"status": "confirmed"}}))
        self.assertEqual(r["state"], "invalid")

    def test_not_applicable_needs_reason(self):
        bad = a.judge_chapter("scope", full("scope", **{"依存IP": {"status": "not_applicable", "reason": " "}}))
        self.assertEqual(bad["state"], "invalid")
        ok = a.judge_chapter("scope", full("scope", **{"依存IP": {"status": "not_applicable", "reason": "単独IP"}}))
        self.assertEqual(ok["state"], "confirmed")

    def test_tbd_stays_unknown_and_unsupported_flagged(self):
        r = a.judge_chapter("normal", full("normal", **{"応答": {"status": "tbd"}, "完了": {"status": "ok"}}))
        self.assertEqual(r["state"], "unknown")
        self.assertEqual(r["items"]["完了"]["diagnostics"], ["unsupported_status"])

    def test_unknown_chapter_key_rejected(self):
        with self.assertRaises(ValueError):
            a.judge_chapter("bogus")

    def test_all_chapters_record_missing_as_unjudged(self):
        r = a.judge_all_chapters({"scope": full("scope"), "extra": {}})
        self.assertEqual(len(r["chapters"]), 9)
        self.assertEqual([c["state"] for c in r["chapters"]].count("unjudged"), 8)
        self.assertFalse(r["complete"])
        self.assertEqual(r["unknownChapterKeys"], ["extra"])

    def test_complete_only_when_all_confirmed(self):
        r = a.judge_all_chapters({k: full(k) for k in a.CHAPTER_TEMPLATE})
        self.assertTrue(r["complete"])

    def test_tasks_independent_with_pinned_versions(self):
        t = a.build_chapter_tasks("p1", {"w": 1}, {"clk": 1})
        self.assertEqual(len({x["id"] for x in t}), 9)
        self.assertEqual(len({x["terminologyDigest"] for x in t}), 1)
        self.assertEqual(len({x["sharedInterfaceDigest"] for x in t}), 1)
        self.assertNotEqual(t[0]["terminologyDigest"],
                            a.build_chapter_tasks("p1", {"w": 2}, {"clk": 1})[0]["terminologyDigest"])
        with self.assertRaises(ValueError):
            a.build_chapter_tasks("p1", {}, {}, template_version="old")

    def test_cycle_keeps_candidates_and_awaits_approval(self):
        r = a.resolve_cross_references({"normal": ["interaction"], "interaction": ["normal", "scope"],
                                        "scope": [], "interface": ["nowhere"]})
        self.assertEqual(r["cyclicChapters"], ["interaction", "normal"])
        self.assertEqual(r["candidates"]["interaction"], ["normal", "scope"])
        self.assertEqual(r["state"]["normal"], "awaiting_approval")
        self.assertEqual(r["state"]["scope"], "resolved")
        self.assertEqual(r["unknownReferences"], ["nowhere"])

    def test_self_reference_is_cycle(self):
        self.assertEqual(a.resolve_cross_references({"scope": ["scope"]})["cyclicChapters"], ["scope"])

    def test_undefined_chapter_reference_is_unknown(self):
        self.assertEqual(a.resolve_cross_references({"interface": ["scope"]})["state"]["interface"], "resolved")
        self.assertEqual(a.resolve_cross_references({"interface": ["nowhere"]})["state"]["interface"], "unknown")

    def test_confirmed_source_ref_must_be_in_inventory(self):
        self.assertEqual(a.judge_chapter("scope", full("scope"), {"su1"})["state"], "confirmed")
        bad = a.judge_chapter("scope", full("scope", **{"前提": {"status": "confirmed", "sourceUnitRefs": ["no-such-unit"]}}), {"su1"})
        self.assertEqual(bad["state"], "invalid")
        self.assertEqual(bad["items"]["前提"]["diagnostics"], ["source_ref_not_in_inventory"])


class AuthoringTest(unittest.TestCase):
    def test_stage_order(self):
        done = []
        for s in a.STAGES:
            done = a.advance(done, s)
        self.assertIsNone(a.next_stage(done))
        with self.assertRaises(ValueError):
            a.advance([], "glossary")
        with self.assertRaises(ValueError):
            a.next_stage(["glossary"])
        with self.assertRaises(ValueError):
            a.advance([], "bogus")

    def test_regenerate_keeps_ids_and_diffs(self):
        ap = {"R1": {"id": "R1", "text": "a"}}
        same = a.regenerate(ap, [{"id": "R1", "text": "a"}])
        self.assertEqual(same["changeProposals"], [])
        r = a.regenerate(ap, [{"id": "R1", "text": "b"}, {"id": "R2", "text": "c"}])
        self.assertEqual(r["approved"]["R1"]["text"], "a")
        self.assertEqual(len(r["newCandidates"]), 1)
        ch = r["changeProposals"][0]
        self.assertEqual(ch["baseDigest"], a.digest("a"))
        with self.assertRaises(PermissionError):
            a.apply_change(ap, ch)
        designer = {"kind": "designer", "id": "me"}
        self.assertEqual(a.apply_change(ap, ch, designer)["R1"]["text"], "b")
        with self.assertRaises(ValueError):
            a.apply_change({"R1": {"text": "z"}}, ch, designer)

    def test_source_edit_forbidden(self):
        with self.assertRaises(PermissionError):
            a.apply_source_edit("x")

    def test_run_stages_executes_in_order(self):
        calls = []
        handlers = {s: (lambda s=s: calls.append(s)) for s in a.STAGES}
        r = a.run_stages(handlers)
        self.assertEqual(calls, list(a.STAGES))
        self.assertEqual((r["completed"], r["failedStage"]), (list(a.STAGES), None))

    def test_run_stages_stops_at_failure_and_resumes_there(self):
        def boom():
            raise RuntimeError("source fetch failed")
        handlers = {s: (lambda: None) for s in a.STAGES}
        handlers["chapter_generation"] = boom
        r = a.run_stages(handlers)
        self.assertEqual(r["completed"], list(a.STAGES[:a.STAGES.index("chapter_generation")]))
        self.assertEqual((r["failedStage"], r["error"]), ("chapter_generation", "source fetch failed"))
        handlers["chapter_generation"] = lambda: None
        resumed = a.run_stages(handlers, r["completed"])
        self.assertEqual((resumed["completed"], resumed["failedStage"]), (list(a.STAGES), None))

    def test_run_stages_without_handler_is_not_skipped(self):
        r = a.run_stages({"inventory": lambda: None})
        self.assertEqual((r["completed"], r["failedStage"], r["error"]),
                         (["inventory"], "chapter_assignment", "no handler registered"))

    def test_evidence_from_other_snapshot_or_profile_rejected(self):
        c = {"sourceRefs": ["u1"], "sourceDigests": {"u1": "sha-1"}}
        index ={"u1": {"digest": "sha-1", "snapshotId": "s", "profileId": "default"}}
        self.assertEqual(a.check_evidence(c, index, snapshot_id="s", profile_id="default"), [])
        self.assertTrue(a.check_evidence(c, index, snapshot_id="other", profile_id="default"))
        self.assertTrue(a.check_evidence(c, index, snapshot_id="s", profile_id="other"))

    def test_approved_id_kept_when_absent_from_candidates(self):
        ap = {"R1": {"id": "R1", "text": "a"}}
        r = a.regenerate(ap, [])
        self.assertEqual(r["approved"], ap)
        self.assertEqual((r["newCandidates"], r["changeProposals"]), ([], []))

    def test_candidates(self):
        self.assertIn("design_proposal_auto_confirmed",
                      a.check_candidate({"origin": "design_proposal", "state": "confirmed"}))
        self.assertEqual(a.check_candidate({"origin": "design_proposal", "text": "depth 8"}), [])
        self.assertIn("missing_source_evidence", a.check_candidate({"text": "t"}))
        self.assertIn("undefined_x_z_must_stay_tbd",
                      a.check_candidate({"text": "out is X", "sourceUnitRefs": ["s"]}))
        self.assertEqual(a.check_candidate({"text": "output is valid", "sourceUnitRefs": ["s"]}), [])
        self.assertEqual(a.classify_x_z("value 1'bz"), "TBD")

    def test_decision_and_rule_change(self):
        item = {"id": "D1"}
        with self.assertRaises(PermissionError):
            a.transition_decision(item, "decided")
        with self.assertRaises(ValueError):
            a.transition_decision(item, "done")
        designer = {"kind": "designer", "id": "me"}
        self.assertEqual(a.transition_decision(item, "decided", designer)["decisionActor"], designer)
        with self.assertRaises(PermissionError):
            a.transition_decision(item, "decided", {"kind": "ai", "id": "model"})
        kw = dict(decision_id="D-FIFO-WRITE", affected_case_refs=["fifo-full-write"])
        self.assertEqual(a.review_rule_change("reject", "reject", "R1", **kw)["kind"], "none")
        r = a.review_rule_change("reject write when full", "allow write when full", "R1", **kw)
        self.assertEqual(r["decision"]["status"], "open")
        self.assertEqual(a.validate_decision(r["decision"]), [])
        self.assertEqual(r["decision"]["affectedCaseRefs"], ["fifo-full-write"])
        with self.assertRaises(ValueError):
            a.review_rule_change("reject", "allow", "R1", decision_id="", affected_case_refs=[])


class CrossReferencePinTest(unittest.TestCase):
    def test_pins_follow_target_draft_digest(self):
        drafts = {"scope": {"id": "D1"}, "interface": {"id": "D2"}}
        resolution = a.resolve_cross_references({"scope": ["interface", "normal"]})
        pins = a.pin_cross_references(resolution, drafts)
        self.assertEqual(list(pins), ["scope->interface"])
        self.assertEqual(a.stale_references(pins, drafts), [])
        self.assertEqual(a.stale_references(pins, dict(drafts, interface={"id": "D2", "x": 1})), ["scope->interface"])
        self.assertEqual(a.stale_references(pins, {"scope": {"id": "D1"}}), ["scope->interface"])

    def test_resume_rejects_mixed_or_stale_partitions(self):
        state = dict(targets=["A", "B"], done=["A"], pending=["B"], snapshotId="S", profileId="P")
        resumed = a.resume_run(state, "A", snapshot_id="S", profile_id="P")
        self.assertEqual(resumed["pending"], ["B"])
        self.assertEqual(resumed["snapshotId"], "S")
        for invalid in (dict(state, pending=["A", "B"]), dict(state, pending=[]),
                        dict(state, pending=["B", "C"]), dict(state, done=["A", "A"])):
            with self.assertRaises(ValueError):
                a.resume_run(invalid, "A")
        with self.assertRaises(ValueError):
            a.resume_run(state, "A", snapshot_id="S2", profile_id="P")
        with self.assertRaises(ValueError):
            a.resume_run(state, "A")


if __name__ == "__main__":
    unittest.main()
