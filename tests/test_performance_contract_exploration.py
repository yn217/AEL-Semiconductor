from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from performance_exploration import AXES, explore, explore_contract, summary

OBS = {"OB1", "OB2"}


class PerformanceExplorationTest(unittest.TestCase):
    def test_missing_context_and_string_refs_are_rejected(self):
        with self.assertRaises(ValueError):
            explore_contract([], [], None, None, 'v1')
        with self.assertRaises(ValueError):
            explore([dict(axis='burst', status='registered', caseRef='C1', obligationRefs='O1')], {'O1'})

    def test_empty_is_all_unexplored(self):
        axes = explore([], OBS)
        self.assertEqual([a["axis"] for a in axes], list(AXES))
        self.assertTrue(all(a["status"] == "unexplored" for a in axes))
        self.assertFalse(summary(axes)["complete"])

    def test_registered_and_not_applicable_are_distinct(self):
        axes = explore([dict(axis="burst", status="registered", caseRef="C1", obligationRefs=["OB1"]),
                        dict(axis="warmup", status="not_applicable", reason="no cache", anchorRef="A-1")], OBS, {"C1"})
        d = {a["axis"]: a for a in axes}
        self.assertEqual(d["burst"]["mapping"], "mapped")
        self.assertFalse(d["burst"]["behaviorVerified"])
        self.assertEqual(d["warmup"]["status"], "not_applicable")
        self.assertEqual(d["stall"]["status"], "unexplored")

    def test_unmapped_and_unknown_registration(self):
        a = {x["axis"]: x for x in explore([dict(axis="stall", status="registered", caseRef="C1")], OBS)}["stall"]
        self.assertEqual(a["mapping"], "unmapped")
        self.assertEqual(a["caseRegistration"], "unknown")

    def test_errors(self):
        bad = [dict(axis="nope", status="registered", caseRef="C1"),
               dict(axis="burst", status="maybe"),
               dict(axis="burst", status="not_applicable", reason=" ", anchorRef="A-1"),
               dict(axis="burst", status="not_applicable", reason="r"),
               dict(axis="burst", status="not_applicable", reason="r", anchorRef="bad anchor"),
               dict(axis="burst", status="unknown", reason=""),
               dict(axis="burst", status="registered", caseRef="bad id"),
               dict(axis="burst", status="registered", caseRef="C1", obligationRefs=["OB9"]),
               dict(axis="burst", status="registered", caseRef="C1", obligationRefs=["OB1", "OB1"])]
        for e in bad:
            with self.assertRaises(ValueError, msg=e):
                explore([e], OBS)
        with self.assertRaises(ValueError):
            explore([dict(axis="burst", status="registered", caseRef="C9")], OBS, {"C1"})
        ok = dict(axis="burst", status="registered", caseRef="C1")
        with self.assertRaises(ValueError):
            explore([ok, ok], OBS)

    def test_complete(self):
        es = [dict(axis=a, status="not_applicable", reason="r", anchorRef="A-1") for a in AXES]
        self.assertTrue(summary(explore(es, OBS))["complete"])

    def test_duplicate_case_ref_across_axes_is_rejected(self):
        with self.assertRaises(ValueError):
            explore([dict(axis="burst", status="registered", caseRef="C1"),
                     dict(axis="stall", status="registered", caseRef="C1")], OBS, {"C1"})

    def test_unconfirmed_case_registration_keeps_summary_incomplete(self):
        es = [dict(axis=AXES[0], status="registered", caseRef="C0")]
        es += [dict(axis=a, status="not_applicable", reason="r", anchorRef="A-1") for a in AXES[1:]]
        self.assertFalse(summary(explore(es, OBS))["complete"])
        self.assertTrue(summary(explore(es, OBS, {"C0"}))["complete"])

    def test_unknown_axis_is_reported_and_keeps_summary_incomplete(self):
        es = [dict(axis=a, status="not_applicable", reason="r", anchorRef="A-1") for a in AXES[1:]]
        es.append(dict(axis=AXES[0], status="unknown", reason="rtl range not found"))
        axes = explore(es, OBS)
        d = {a["axis"]: a for a in axes}
        self.assertEqual(d[AXES[0]], dict(axis=AXES[0], status="unknown", reason="rtl range not found", mapping="unknown"))
        self.assertFalse(summary(axes)["complete"])
        self.assertEqual(summary(axes)["counts"]["unknown"], 1)

    def test_pairs_are_paged_with_cursor_and_cover_every_pair(self):
        from performance_exploration import explore_pairs
        axes = explore([], OBS)
        seen, cursor = [], None
        while True:
            page_result = explore_pairs(axes, "p", "v1", cursor=cursor, size=10)
            seen += [tuple(i["value"]["axes"]) for i in page_result["items"]]
            cursor = page_result["cursor"]
            if cursor["exhausted"]:
                break
        self.assertEqual(page_result["total"], "55")
        self.assertEqual(len(seen), 55)
        self.assertEqual(len(set(seen)), 55)
        self.assertTrue(all(i["value"]["combinationState"] == "unexplored" for i in page_result["items"]))

    def test_pairs_reject_foreign_cursor_and_incomplete_axes(self):
        from performance_exploration import explore_pairs
        axes = explore([], OBS)
        first = explore_pairs(axes, "p", "v1", size=5)
        with self.assertRaises(ValueError):
            explore_pairs(axes, "p", "v2", cursor=first["cursor"], size=5)
        with self.assertRaises(ValueError):
            explore_pairs(axes[:-1], "p", "v1")


class PerformanceRegistryIntegrationTest(unittest.TestCase):
    def _model(self):
        from types import SimpleNamespace
        return SimpleNamespace(profile="p", by_kind={"VerificationObligation": [
            dict(id="OB1", profileId="p"), dict(id="OB2", profileId="p"),
            dict(id="OB3", profileId="other")]})

    def test_register_and_map_to_09(self):
        from interaction_cases import register_performance_candidates
        from coverage_report import map_performance_candidates
        model = self._model()
        known = {o["id"] for o in model.by_kind["VerificationObligation"] if o["profileId"] == "p"}
        entries = [dict(axis="burst", status="registered", caseRef="C1", obligationRefs=["OB1"]),
                   dict(axis="stall", status="registered", caseRef="C2"),
                   dict(axis="warmup", status="not_applicable", reason="no cache", anchorRef="A-1")]
        r = explore_contract(entries, known, {"C1", "C2"}, "p", "v1")
        reg = register_performance_candidates(r, "p", "v1")
        self.assertEqual(reg["rejected"], [])
        self.assertEqual(len(reg["registered"]), len(AXES))
        by = {c["id"]: c for c in reg["registered"]}
        self.assertEqual(by["C1"]["explorationState"], "registered")
        self.assertEqual(by["PERF-load_zero"]["explorationState"], "unexplored")
        self.assertEqual(by["PERF-warmup"]["explorationState"], "not_applicable")
        self.assertTrue(all(c["reviewState"] == "candidate" for c in by.values()))
        self.assertFalse(reg["behaviorVerified"])
        res = map_performance_candidates(model, reg["registered"])
        self.assertEqual(res["mapped"], {"C1": ["OB1"]})
        self.assertIn("C2", res["unmapped"])
        self.assertIn("PERF-load_zero", res["unmapped"])
        self.assertEqual(res["outOfScope"], ["PERF-warmup"])
        self.assertEqual(res["obligationsWithoutCandidate"], ["OB2"])

    def test_unknown_axis_is_listed_apart_and_anchor_is_kept(self):
        from interaction_cases import register_performance_candidates, mark_performance_stale
        from coverage_report import map_performance_candidates
        entries = [dict(axis="burst", status="unknown", reason="rtl range not found"),
                   dict(axis="warmup", status="not_applicable", reason="no cache", anchorRef="A-1")]
        r = explore_contract(entries, set(), None, "p", "v1")
        reg = register_performance_candidates(r, "p", "v1")
        by = {c["id"]: c for c in reg["registered"]}
        self.assertEqual(by["PERF-warmup"]["anchorRef"], "A-1")
        res = map_performance_candidates(self._model(), reg["registered"])
        self.assertEqual(res["unknown"], ["PERF-burst"])
        self.assertNotIn("PERF-burst", res["unmapped"])
        stale = mark_performance_stale(reg["registered"], "v2")
        self.assertTrue(all(c["stale"] for c in stale))
        self.assertFalse(any(c["stale"] for c in mark_performance_stale(reg["registered"], "v1")))

    def test_obligation_of_other_profile_is_dangling(self):
        from interaction_cases import register_performance_candidates
        from coverage_report import map_performance_candidates
        r = explore_contract([dict(axis="burst", status="registered", caseRef="C1", obligationRefs=["OB3"])],
                             {"OB3"}, {"C1"}, "p", "v1")
        reg = register_performance_candidates(r, "p")
        res = map_performance_candidates(self._model(), reg["registered"])
        self.assertEqual(res["danglingRefs"], {"C1": ["OB3"]})
        self.assertEqual(res["mapped"], {})

    def test_profile_and_version_differences_are_rejected(self):
        from interaction_cases import register_performance_candidates
        r = explore_contract([], OBS, None, "p", "v1")
        for args, reason in ((("other", "v1"), "profile_mismatch"), (("p", "v2"), "version_mismatch")):
            out = register_performance_candidates(r, *args)
            self.assertEqual(out["registered"], [])
            self.assertEqual(out["rejected"][0]["reason"], reason)
        self.assertEqual(register_performance_candidates(r, "p")["rejected"], [])
        self.assertEqual(len(register_performance_candidates(r, "p", "v1")["registered"]), len(AXES))

    def test_unregistered_case_is_rejected_before_registration(self):
        with self.assertRaises(ValueError):
            explore_contract([dict(axis="burst", status="registered", caseRef="C9")], OBS, {"C1"}, "p", "v1")


if __name__ == "__main__":
    unittest.main()
