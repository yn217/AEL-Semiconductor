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
                        dict(axis="warmup", status="not_applicable", reason="no cache")], OBS, {"C1"})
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
               dict(axis="burst", status="not_applicable", reason=" "),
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
        es = [dict(axis=a, status="not_applicable", reason="r") for a in AXES]
        self.assertTrue(summary(explore(es, OBS))["complete"])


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
                   dict(axis="warmup", status="not_applicable", reason="no cache")]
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
