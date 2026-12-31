"""docs/40 §8.3 clock/reset exploration candidates: registration, obligation mapping, MTBF basis, unexplored vs out_of_scope."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import clock_reset_exploration as cx


def cand(cid, category="reset", **kw):
    return dict(dict(id=cid, category=category, operands={"x": 1}), **kw)


class Exploration(unittest.TestCase):
    def test_registration_preserves_scope_and_evidence(self):
        from sael.analysis.clock_reset_exploration import register
        item = dict(id='C1', category='reset', operands={'source_reset': 'asserted'}, profileId='P',
                    specVersion='v1', snapshotId='S', sourceAnchors=['A'], expectations={'accept': 'unknown'})
        row = register([item])['candidates'][0]
        self.assertEqual((row['profileId'], row['specVersion'], row['snapshotId']), ('P', 'v1', 'S'))
        item['sourceAnchors'].append('B')
        self.assertEqual(row['sourceAnchors'], ['A'])

    def test_registered_unknown_and_out_of_scope_remain_distinct(self):
        result = cx.explore('P', 'v1', out_of_scope={'reset': 'no reset'})
        counts = cx.coverage(result['candidates'], [])['categories']
        self.assertGreater(counts['reset']['out_of_scope'], 0)
        self.assertEqual(counts['mode']['unknown'], 1)
        self.assertEqual(cx.mtbf(dict(technologyBasis='lib', mtbfSeconds=float('nan')))['status'], 'unknown')

    def test_all_spec_categories_accepted_and_default_unexplored(self):
        res = cx.register([cand("C%d" % i, c) for i, c in enumerate(cx.CATEGORIES)])
        self.assertEqual(res["errors"], [])
        self.assertEqual({r["status"] for r in res["candidates"]}, {"unexplored"})
        self.assertEqual({r["review"] for r in res["candidates"]}, {"draft"})

    def test_rejects_bad_rows_without_repair(self):
        res = cx.register([cand("A"), cand("A"), cand("B", "bogus"), cand("C", status="done"),
                           cand("D", status="out_of_scope"), cand("E", operands={}), "x"])
        self.assertEqual([e["code"] for e in res["errors"]],
                         ["ID_INVALID_OR_DUPLICATE", "CATEGORY_UNKNOWN", "STATUS_UNKNOWN",
                          "OUT_OF_SCOPE_REASON_MISSING", "OPERANDS_MISSING", "ID_INVALID_OR_DUPLICATE"])
        self.assertEqual(len(res["candidates"]), 1)

    def test_unexplored_distinct_from_out_of_scope_and_unregistered(self):
        rows = [cand("A", "reset", obligationRefs=["OB1"]),
                cand("B", "reset", status="out_of_scope", reason="no reset in IP", obligationRefs=["OB1"]),
                cand("C", "mode", status="explored", obligationRefs=["OB1"])]
        cov = cx.coverage(rows, ["OB1"])
        self.assertEqual(cov["categories"]["reset"], dict(explored=0, unexplored=1, out_of_scope=1))
        self.assertIn("pulse_width_interval", cov["notRegistered"])
        self.assertNotIn("reset", cov["notRegistered"])
        self.assertIsNone(cov["complete"])

    def test_obligation_mapping_unmapped_and_unknown_refs(self):
        cov = cx.coverage([cand("A"), cand("B", obligationRefs=["NOPE"]), cand("C", obligationRefs=["OB1"])], ["OB1"])
        self.assertEqual(cov["unmapped"], ["A"])
        self.assertEqual(cov["unknownObligationRefs"], ["B"])

    def test_errors_never_complete(self):
        self.assertFalse(cx.coverage([cand("A", "bogus")], [])["complete"])

    def test_mtbf_requires_technology_basis(self):
        self.assertEqual(cx.mtbf({"mtbfSeconds": 1e9})["status"], "unknown")
        self.assertEqual(cx.mtbf({"technologyBasis": " ", "mtbfSeconds": 1e9})["status"], "unknown")
        self.assertEqual(cx.mtbf({"technologyBasis": "lib X 7nm", "mtbfSeconds": -1})["status"], "unknown")
        ok = cx.mtbf({"technologyBasis": "lib X 7nm", "mtbfSeconds": 1e9})
        self.assertEqual((ok["status"], ok["safetyClaim"]), ("stated", "none"))
        self.assertEqual(cx.mtbf(None)["status"], "unknown")


class Model:
    profile = "P1"
    by_kind = {"VerificationObligation": [dict(id="OB1", profileId="P1"), dict(id="OB2", profileId="P1"),
                                          dict(id="OBX", profileId="P2")]}


class Enumeration(unittest.TestCase):
    def setUp(self):
        self.res = cx.explore("P1", "v1", modes=["lowpower", "normal"])
        self.rows = self.res["candidates"]

    def by_cat(self, cat):
        return [r for r in self.rows if r["category"] == cat]

    def test_every_category_has_concrete_combinations(self):
        for cat in cx.CATEGORIES:
            self.assertTrue(self.by_cat(cat), cat)
        self.assertEqual(len(self.by_cat("clock_run_stop")), 4)
        self.assertEqual(len(self.by_cat("icg_enable_test_enable")), 4)
        self.assertEqual(len(self.by_cat("one_side_reset_in_flight")), 6)
        self.assertEqual(len(self.by_cat("mode")), 2)
        ops = [r["operands"] for r in self.by_cat("clock_run_stop")]
        self.assertIn({"source_clock": "stop", "dest_clock": "run"}, ops)
        self.assertIn({"enable": 0, "test_enable": 1}, [r["operands"] for r in self.by_cat("icg_enable_test_enable")])
        self.assertEqual(len({r["id"] for r in self.rows}), len(self.rows))

    def test_rows_pass_register_and_stay_unexplored_unknown_expected(self):
        reg = cx.register(self.rows)
        self.assertEqual(reg["errors"], [])
        self.assertEqual({r["explorationState"] for r in self.rows}, {"unexplored"})
        self.assertTrue(all(r["unknownChannels"] == ["expected"] for r in self.rows))
        self.assertIsNone(self.res["complete"])

    def test_mode_without_spec_modes_is_unknown_not_guessed(self):
        res = cx.explore("P1", "v1")
        modes = [r for r in res["candidates"] if r["category"] == "mode"]
        self.assertEqual([r["explorationState"] for r in modes], ["unknown"])
        self.assertIsNone(modes[0]["operands"]["mode"])

    def test_out_of_scope_needs_reason_and_is_not_unexplored(self):
        res = cx.explore("P1", "v1", out_of_scope={"mux_switch_request": "no clock mux"})
        mux = [r for r in res["candidates"] if r["category"] == "mux_switch_request"]
        self.assertEqual({(r["explorationState"], r["reason"]) for r in mux}, {("out_of_scope", "no clock mux")})
        for bad in ({"mux_switch_request": " "}, {"bogus": "x"}):
            with self.assertRaises(ValueError):
                cx.explore("P1", "v1", out_of_scope=bad)
        with self.assertRaises(ValueError):
            cx.explore("", "v1")

    def test_register_for_33_35_profile_and_version(self):
        import interaction_cases as ic
        obs = [dict(id="OB1", candidateRefs=["CR-reset-01", "CR-reset-02"])]
        ok = ic.register_clock_reset_candidates(self.res, obs, "P1", "v1")
        by = {r["id"]: r for r in ok["registered"]}
        self.assertEqual(by["CR-reset-01"]["obligationRefs"], ["OB1"])
        self.assertEqual(by["CR-reset-03"]["obligationRefs"], [])
        self.assertEqual(by["CR-reset-01"]["reviewState"], "candidate")
        self.assertFalse(ok["behaviorVerified"])
        self.assertEqual(ic.register_clock_reset_candidates(self.res, obs, "P2")["rejected"][0]["reason"],
                         "profile_mismatch")
        self.assertEqual(ic.register_clock_reset_candidates(self.res, obs, "P1", "v2")["rejected"][0]["reason"],
                         "version_mismatch")
        with self.assertRaises(ValueError):
            ic.register_clock_reset_candidates(self.res, [dict(id="OB1", candidateRefs=["NOPE"])], "P1")

    def test_09_mapping_unknown_and_unmapped_stay_unconfirmed(self):
        import interaction_cases as ic
        import coverage_report as cr
        res = cx.explore("P1", "v1", out_of_scope={"reset": "none"})
        obs = [dict(id="OB1", candidateRefs=["CR-clock_run_stop-01", "CR-mode-01"]),
               dict(id="OBX", candidateRefs=["CR-clock_run_stop-02"])]
        reg = ic.register_clock_reset_candidates(res, obs, "P1", "v1")["registered"]
        m = cr.map_clock_reset_candidates(Model, reg)
        self.assertEqual(m["mapped"], {"CR-clock_run_stop-01": ["OB1"]})
        self.assertEqual(m["danglingRefs"], {"CR-clock_run_stop-02": ["OBX"]})
        self.assertIn("CR-clock_run_stop-02", m["unmapped"])
        self.assertIn("CR-mode-01", m["unknown"])
        self.assertTrue(all(i.startswith("CR-reset-") for i in m["outOfScope"]))
        self.assertEqual(m["obligationsWithoutCandidate"], ["OB2"])
        self.assertNotIn("CR-reset-01", m["unmapped"])


if __name__ == "__main__":
    unittest.main()
