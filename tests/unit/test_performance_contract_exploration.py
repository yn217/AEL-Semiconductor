from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from performance_exploration import AXES, explore, explore_contract, explore_pairs, summary

OBS = {"OB1", "OB2"}


def contract(entries, known=OBS, registered=None, profile="p", version="v1"):
    return explore_contract(entries, known, registered, profile, version, "S1", "inst0")


class PerformanceExplorationTest(unittest.TestCase):
    def test_missing_context_and_string_refs_are_rejected(self):
        with self.assertRaises(ValueError):
            explore_contract([], [], None, None, 'v1', 'S1', 'inst0')
        with self.assertRaises(ValueError):
            explore_contract([], [], None, 'p', 'v1', '', 'inst0')
        with self.assertRaises(ValueError):
            explore([dict(axis='burst', status='registered', caseRef='C1', anchorRef='A-1', obligationRefs='O1')], {'O1'})

    def test_empty_is_all_unexplored(self):
        axes = explore([], OBS)
        self.assertEqual([a["axis"] for a in axes], list(AXES))
        self.assertTrue(all(a["status"] == "unexplored" for a in axes))
        self.assertFalse(summary(axes)["complete"])

    def test_registered_and_not_applicable_are_distinct(self):
        axes = explore([dict(axis="burst", status="registered", caseRef="C1", anchorRef="A-2", obligationRefs=["OB1"]),
                        dict(axis="warmup", status="not_applicable", reason="no cache", anchorRef="A-1")], OBS, {"C1"})
        d = {a["axis"]: a for a in axes}
        self.assertEqual(d["burst"]["mapping"], "mapped")
        self.assertFalse(d["burst"]["behaviorVerified"])
        self.assertEqual(d["warmup"]["status"], "not_applicable")
        self.assertEqual(d["stall"]["status"], "unexplored")

    def test_unmapped_and_unknown_registration(self):
        a = {x["axis"]: x for x in explore([dict(axis="stall", status="registered", caseRef="C1", anchorRef="A-3")], OBS)}["stall"]
        self.assertEqual(a["mapping"], "unmapped")
        self.assertEqual(a["caseRegistration"], "unknown")

    def test_errors(self):
        bad = [dict(axis="nope", status="registered", caseRef="C1", anchorRef="A-1"),
               dict(axis="burst", status="maybe"),
               dict(axis="burst", status="not_applicable", reason=" ", anchorRef="A-1"),
               dict(axis="burst", status="not_applicable", reason="r"),
               dict(axis="burst", status="not_applicable", reason="r", anchorRef="bad anchor"),
               dict(axis="burst", status="unknown", reason=""),
               dict(axis="burst", status="registered", caseRef="bad id", anchorRef="A-1"),
               dict(axis="burst", status="registered", caseRef="C1", anchorRef="A-1", obligationRefs=["OB9"]),
               dict(axis="burst", status="registered", caseRef="C1", anchorRef="A-1", obligationRefs=["OB1", "OB1"]),
               dict(axis="burst", status="registered", caseRef="C1"),
               dict(axis="burst", status="not_applicable", reason="r", anchorRef="A-1",
                    evaluation={"reachability": {"state": "established", "anchorRef": "A-2"}})]
        for e in bad:
            with self.assertRaises(ValueError, msg=e):
                explore([e], OBS)
        with self.assertRaises(ValueError):
            explore([dict(axis="burst", status="registered", caseRef="C9", anchorRef="A-1")], OBS, {"C1"})
        ok = dict(axis="burst", status="registered", caseRef="C1", anchorRef="A-1")
        with self.assertRaises(ValueError):
            explore([ok, ok], OBS)

    def test_complete(self):
        es = [dict(axis=a, status="not_applicable", reason="r", anchorRef="A-1") for a in AXES]
        self.assertTrue(summary(explore(es, OBS))["complete"])

    def test_duplicate_case_ref_across_axes_is_rejected(self):
        with self.assertRaises(ValueError):
            explore([dict(axis="burst", status="registered", caseRef="C1", anchorRef="A-1"),
                     dict(axis="stall", status="registered", caseRef="C1", anchorRef="A-1")], OBS, {"C1"})

    def test_unconfirmed_case_registration_keeps_summary_incomplete(self):
        es = [dict(axis=AXES[0], status="registered", caseRef="C0", anchorRef="A-1")]
        es += [dict(axis=a, status="not_applicable", reason="r", anchorRef="A-1") for a in AXES[1:]]
        self.assertFalse(summary(explore(es, OBS))["complete"])
        self.assertTrue(summary(explore(es, OBS, {"C0"}))["complete"])

    def test_unknown_axis_is_reported_and_keeps_summary_incomplete(self):
        es = [dict(axis=a, status="not_applicable", reason="r", anchorRef="A-1") for a in AXES[1:]]
        es.append(dict(axis=AXES[0], status="unknown", reason="rtl range not found"))
        axes = explore(es, OBS)
        d = {a["axis"]: a for a in axes}
        self.assertEqual({k: d[AXES[0]][k] for k in ("status", "reason", "mapping", "anchorRef")},
                         dict(status="unknown", reason="rtl range not found", mapping="unknown", anchorRef=None))
        self.assertEqual(d[AXES[0]]["evaluation"]["applicability"], "unknown")
        self.assertFalse(summary(axes)["complete"])
        self.assertEqual(summary(axes)["counts"]["unknown"], 1)

    def test_pairs_are_paged_with_cursor_and_cover_every_pair(self):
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
        axes = explore([], OBS)
        first = explore_pairs(axes, "p", "v1", size=5)
        with self.assertRaises(ValueError):
            explore_pairs(axes, "p", "v2", cursor=first["cursor"], size=5)
        with self.assertRaises(ValueError):
            explore_pairs(axes[:-1], "p", "v1")

    def test_evaluation_is_independent_and_defaults_to_unknown(self):
        ev = {"reachability": {"state": "established", "anchorRef": "A-9"}}
        d = {a["axis"]: a for a in explore([dict(axis="burst", status="registered", caseRef="C1", anchorRef="A-1",
                                                 evaluation=ev)], OBS, {"C1"})}
        self.assertEqual(d["burst"]["evaluation"]["applicability"], "applicable")
        self.assertEqual(d["burst"]["evaluation"]["reachability"], dict(state="established", anchorRef="A-9"))
        self.assertEqual(d["burst"]["evaluation"]["expectation"], dict(state="unknown", anchorRef=None))
        self.assertEqual(d["burst"]["evaluation"]["evidence"], dict(state="unknown", anchorRef=None))
        self.assertEqual(d["stall"]["evaluation"]["applicability"], "unknown")
        self.assertEqual(d["warmup"]["evaluation"]["reachability"]["state"], "unknown")

    def test_evaluation_rejects_bad_state_and_missing_anchor(self):
        for ev in ({"reachability": {"state": "maybe"}},
                   {"expectation": {"state": "established"}},
                   {"unknown_key": {"state": "unknown"}}):
            with self.assertRaises(ValueError, msg=ev):
                explore([dict(axis="burst", status="registered", caseRef="C1", anchorRef="A-1", evaluation=ev)], OBS)

    def test_pair_state_is_explicit_and_not_taken_from_axes(self):
        axes = explore([dict(axis="burst", status="not_applicable", reason="no burst", anchorRef="A-1")], OBS)
        pairs = [dict(pair=["stall", "burst"], status="registered", caseRef="C5", anchorRef="A-5"),
                 dict(pair=["load_zero", "warmup"], status="not_applicable", reason="no cache", anchorRef="A-6")]
        out = explore_pairs(axes, "p", "v1", size=55, pairs=pairs, known_obligations=OBS, registered_cases={"C5"})
        by = {tuple(i["value"]["axes"]): i["value"] for i in out["items"]}
        self.assertEqual(by[("burst", "stall")]["combinationState"], "registered")
        self.assertEqual(by[("burst", "stall")]["caseRegistration"], "registered")
        self.assertEqual(by[("burst", "stall")]["axisStates"], ["not_applicable", "unexplored"])
        self.assertEqual(by[("load_zero", "burst")]["combinationState"], "unexplored")
        self.assertEqual(by[("load_zero", "burst")]["axisStates"], ["unexplored", "not_applicable"])
        self.assertEqual(by[("load_zero", "warmup")]["combinationState"], "not_applicable")
        self.assertEqual(by[("load_zero", "warmup")]["anchorRef"], "A-6")
        self.assertEqual(by[("burst", "burst")]["combinationState"], "unexplored")

    def test_pair_rejects_bad_input(self):
        axes = explore([], OBS)
        bad = [[dict(pair=["nope", "burst"], status="unknown", reason="r")],
               [dict(pair=["burst", "stall"], status="unknown", reason="r"),
                dict(pair=["stall", "burst"], status="unknown", reason="r")],
               [dict(pair=["burst", "stall"], status="not_applicable", reason="r")],
               [dict(pair=["burst", "stall"], status="registered", caseRef="C9", anchorRef="A-1")],
               [dict(pair=["burst", "stall"], status="unknown", reason="r", evaluation={})],
               [dict(pair=["burst"], status="unknown", reason="r")]]
        for entries in bad:
            with self.assertRaises(ValueError, msg=entries):
                explore_pairs(axes, "p", "v1", pairs=entries, known_obligations=OBS, registered_cases={"C1"})
        with self.assertRaises(ValueError):
            explore_pairs(axes, "p", "v1", pairs=[dict(pair=["burst", "stall"], status="registered", caseRef="C1",
                                                       anchorRef="A-1", obligationRefs=["OB9"])],
                          known_obligations=OBS, registered_cases={"C1"})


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
        entries = [dict(axis="burst", status="registered", caseRef="C1", anchorRef="A-1", obligationRefs=["OB1"]),
                   dict(axis="stall", status="registered", caseRef="C2", anchorRef="A-2"),
                   dict(axis="warmup", status="not_applicable", reason="no cache", anchorRef="A-1")]
        r = contract(entries, known, {"C1", "C2"})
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
        r = contract(entries, set(), None)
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
        r = contract([dict(axis="burst", status="registered", caseRef="C1", anchorRef="A-1", obligationRefs=["OB3"])],
                     {"OB3"}, {"C1"})
        reg = register_performance_candidates(r, "p")
        res = map_performance_candidates(self._model(), reg["registered"])
        self.assertEqual(res["danglingRefs"], {"C1": ["OB3"]})
        self.assertEqual(res["mapped"], {})

    def test_profile_and_version_differences_are_rejected(self):
        from interaction_cases import register_performance_candidates
        r = contract([], OBS, None)
        for args, reason in ((("other", "v1"), "profile_mismatch"), (("p", "v2"), "version_mismatch")):
            out = register_performance_candidates(r, *args)
            self.assertEqual(out["registered"], [])
            self.assertEqual(out["rejected"][0]["reason"], reason)
        self.assertEqual(register_performance_candidates(r, "p")["rejected"], [])
        self.assertEqual(len(register_performance_candidates(r, "p", "v1")["registered"]), len(AXES))

    def test_unregistered_case_is_rejected_before_registration(self):
        with self.assertRaises(ValueError):
            contract([dict(axis="burst", status="registered", caseRef="C9", anchorRef="A-1")], OBS, {"C1"})

    def test_registration_keeps_snapshot_anchor_and_unconfirmed_registry(self):
        from interaction_cases import register_performance_candidates
        from coverage_report import map_performance_candidates
        r = contract([dict(axis="burst", status="registered", caseRef="C1", anchorRef="A-1", obligationRefs=["OB1"])],
                     OBS, None)
        reg = register_performance_candidates(r, "p", "v1")
        by = {c["id"]: c for c in reg["registered"]}
        self.assertEqual((by["C1"]["snapshot"], by["C1"]["instanceScope"], by["C1"]["anchorRef"]), ("S1", "inst0", "A-1"))
        self.assertEqual(by["C1"]["caseRegistration"], "unknown")
        res = map_performance_candidates(self._model(), reg["registered"])
        self.assertEqual(res["registrationUnknown"], ["C1"])
        self.assertEqual(res["mapped"], {"C1": ["OB1"]})

    def test_pairs_and_axes_are_planned_as_rows_and_duplicate_ids_are_rejected(self):
        from interaction_cases import plan_performance_candidates, register_performance_pairs
        r = contract([], OBS, {"C1"})
        pairs = explore_pairs(explore([], OBS), "p", "v1", size=55,
                              pairs=[dict(pair=["burst", "stall"], status="registered", caseRef="C1", anchorRef="A-1")],
                              known_obligations=OBS, registered_cases={"C1"})
        reg = register_performance_pairs(pairs, "p", "S1", "v1")
        self.assertEqual([c["id"] for c in reg["registered"]], ["C1"])
        self.assertEqual(reg["registered"][0]["snapshot"], "S1")
        plan = plan_performance_candidates("T1", r, "p", "v1", pairs=pairs)
        self.assertEqual(len(plan["rows"]), len(AXES))
        self.assertIn("PERF-burst", plan["registrations"])
        self.assertNotIn("C1", plan["registrations"])
        self.assertEqual(plan["rejected"], [])
        self.assertEqual(plan["queue"][0]["value"]["candidateId"], "PERF-burst")
        dup = contract([dict(axis="burst", status="registered", caseRef="C1", anchorRef="A-1")], OBS, {"C1"})
        with self.assertRaises(ValueError):
            plan_performance_candidates("T1", dup, "p", "v1", pairs=pairs)

    def test_stale_on_snapshot_profile_and_obligation_change(self):
        from interaction_cases import register_performance_candidates, mark_performance_stale
        r = contract([dict(axis="burst", status="registered", caseRef="C1", anchorRef="A-1", obligationRefs=["OB1"])],
                     OBS, {"C1"})
        reg = register_performance_candidates(r, "p", "v1")["registered"]
        self.assertFalse(any(c["stale"] for c in mark_performance_stale(reg, "v1", "S1", {"OB1"}, "p")))
        self.assertTrue(all(c["stale"] for c in mark_performance_stale(reg, "v1", "S2")))
        self.assertTrue(all(c["stale"] for c in mark_performance_stale(reg, "v1", profile_id="q")))
        by = {c["id"]: c for c in mark_performance_stale(reg, "v1", obligation_ids={"OB2"})}
        self.assertTrue(by["C1"]["stale"])


if __name__ == "__main__":
    unittest.main()
