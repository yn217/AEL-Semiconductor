"""#347 docs/46 §9.3: RAS candidates registered to 33-35 and mapped to 09 obligations; profile/version differences."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ras_exploration as ras
from interaction_cases import plan_ras_candidates, register_ras_candidates
from coverage_report import map_ras_candidates
from decision_table import DecisionTablePreview, ras_weight_table

SECDED = dict(dataBits=64, checkBits=8, guaranteedCorrection=1, guaranteedDetection=2)
PARITY = dict(dataBits=8, checkBits=1, guaranteedCorrection=0, guaranteedDetection=1)
OBS = [dict(id="OB1", candidateRefs=["RAS-weight-1-data-read"]),
       dict(id="OB2", candidateRefs=["RAS-weight-1-data-read", "RAS-weight-2-data-write"])]
EXCL = [dict(candidateRef="RAS-weight-3+-check-write", reason="not injected in this IP", anchorRef="A1")]


def build(protection=SECDED, profile="p", version="v1", **rules):
    cands = ras.bind_scope(ras.enumerate_candidates(protection, **rules), profile, version)
    return cands, ras.map_to_obligations(cands, OBS, EXCL)


class Registration(unittest.TestCase):
    def test_states_kept_and_never_verified(self):
        cands, mapping = build()
        reg = register_ras_candidates(cands, mapping, "p", "v1")
        self.assertEqual((reg["rejected"], reg["behaviorVerified"]), ([], False))
        rec = {r["id"]: r for r in reg["registered"]}
        self.assertEqual(len(rec), len(cands))
        self.assertEqual((rec["RAS-weight-1-data-read"]["explorationState"], rec["RAS-weight-1-data-read"]["obligationRefs"]),
                         ("explored", ["OB1", "OB2"]))
        self.assertEqual(rec["RAS-weight-1-data-write"]["explorationState"], "unknown")
        self.assertEqual(rec["RAS-weight-3+-data-read"]["explorationState"], "unknown")
        self.assertEqual(rec["RAS-weight-3+-data-read"]["unknownChannels"], ["expected"])
        na = rec["RAS-weight-3+-check-write"]
        self.assertEqual((na["explorationState"], na["reason"], na["anchorRef"]),
                         ("not_applicable", "not injected in this IP", "A1"))
        self.assertEqual(rec["RAS-scrub_write-same-line"]["explorationState"], "unknown")
        self.assertEqual({r["reviewState"] for r in reg["registered"]}, {"candidate"})

    def test_declared_rules_make_axes_defined(self):
        cands, mapping = build(scrub_write_priority="write", reset_rule="r", notification_rule="n")
        reg = {r["id"]: r for r in register_ras_candidates(cands, mapping, "p")["registered"]}
        self.assertEqual(reg["RAS-scrub_write-same-line"]["explorationState"], "not_explored")

    def test_other_profile_or_version_rejected(self):
        cands, mapping = build()
        self.assertEqual({r["reason"] for r in register_ras_candidates(cands, mapping, "q")["rejected"]},
                         {"profile_mismatch"})
        res = register_ras_candidates(cands, mapping, "p", "v2")
        self.assertEqual(({r["reason"] for r in res["rejected"]}, res["registered"]), ({"version_mismatch"}, []))
        unbound = ras.bind_scope(ras.enumerate_candidates(SECDED), None)
        um = ras.map_to_obligations(unbound, [])
        self.assertEqual(len(register_ras_candidates(unbound, um, "p")["rejected"]), len(unbound))
        self.assertEqual(register_ras_candidates(cands, mapping, "p")["rejected"], [])

    def test_protection_profile_difference_changes_expectation(self):
        secded, _ = build(SECDED)
        parity, _ = build(PARITY)
        get = lambda cs, k: next(c for c in cs if c["id"] == k)
        self.assertEqual(get(secded, "RAS-weight-1-data-read")["expected"], "corrected")
        self.assertEqual(get(parity, "RAS-weight-1-data-read")["expected"], "detected")
        self.assertEqual(get(parity, "RAS-weight-2-data-read")["definition"], "unknown")

    def test_malformed_input_rejected(self):
        cands, mapping = build()
        with self.assertRaises(ValueError):
            register_ras_candidates(cands + cands[:1], mapping, "p")
        with self.assertRaises(ValueError):
            register_ras_candidates(cands, mapping[1:], "p")
        with self.assertRaises(ValueError):
            register_ras_candidates(cands[1:], mapping, "p")
        with self.assertRaises(ValueError):
            register_ras_candidates(cands, mapping + mapping[:1], "p")

    def test_plan_pages_unexplored_and_unknown_candidates_and_keeps_cursor(self):
        cands, mapping = build()
        expected = {r["id"] for r in register_ras_candidates(cands, mapping, "p", "v1")["registered"]
                    if r["explorationState"] in ("not_explored", "unknown")}
        self.assertIn("RAS-scrub_write-same-line", expected)
        self.assertIn("RAS-weight-3+-data-read", expected)
        self.assertNotIn("RAS-weight-1-data-read", expected)
        plan = plan_ras_candidates("T", "p", "v1", cands, mapping, page_size=2)
        seen, cursor = [], plan["cursor"]
        seen.extend(item["value"]["candidateId"] for item in plan["queue"])
        while not cursor["exhausted"]:
            step = plan_ras_candidates("T", "p", "v1", cands, mapping, cursor=cursor, page_size=2)
            seen.extend(item["value"]["candidateId"] for item in step["queue"])
            cursor = step["cursor"]
        self.assertEqual(set(seen), expected)
        self.assertEqual(len(seen), len(expected))
        self.assertFalse(plan["behaviorVerified"])
        with self.assertRaises(ValueError):
            plan_ras_candidates("T", "p", "v2", cands, mapping, cursor=plan["cursor"])


class ObligationMapping(unittest.TestCase):
    def reg(self):
        cands, mapping = build()
        return register_ras_candidates(cands, mapping, "p", "v1")["registered"]

    def model(self, records):
        return SimpleNamespace(profile="p", by_kind={"VerificationObligation": records})

    def test_mapping_to_09_obligations(self):
        res = map_ras_candidates(self.model([dict(id="OB1", profileId="p"), dict(id="OB2", profileId="p"),
                                             dict(id="OB9", profileId="p")]), self.reg())
        self.assertEqual(res["mapped"]["RAS-weight-1-data-read"], ["OB1", "OB2"])
        self.assertIn("RAS-weight-1-data-write", res["unknown"])
        self.assertNotIn("RAS-weight-1-data-write", res["unmapped"])
        self.assertIn("RAS-weight-3+-check-write", res["outOfScope"])
        self.assertNotIn("RAS-weight-3+-check-write", res["unmapped"])
        self.assertIn("RAS-weight-3+-data-read", res["unknown"])
        self.assertNotIn("RAS-weight-3+-data-read", res["unmapped"])
        self.assertEqual(res["obligationsWithoutCandidate"], ["OB9"])

    def test_unknown_candidate_keeps_explicit_obligation_ref(self):
        res = map_ras_candidates(self.model([dict(id="OB1", profileId="p"), dict(id="OB2", profileId="p")]), self.reg())
        self.assertEqual(res["mapped"]["RAS-weight-2-data-write"], ["OB2"])
        self.assertIn("RAS-weight-2-data-write", res["unknown"])
        self.assertNotIn("RAS-weight-2-data-write", res["unmapped"])
        res = map_ras_candidates(self.model([dict(id="OB1", profileId="p")]), self.reg())
        self.assertEqual(res["danglingRefs"]["RAS-weight-2-data-write"], ["OB2"])
        self.assertIn("RAS-weight-2-data-write", res["unknown"])

    def test_dangling_for_missing_deprecated_or_other_profile_obligation(self):
        for records in ([], [dict(id="OB1", profileId="x"), dict(id="OB2", profileId="p", lifecycle="deprecated")]):
            res = map_ras_candidates(self.model(records), self.reg())
            self.assertEqual(res["mapped"], {})
            self.assertEqual(res["danglingRefs"]["RAS-weight-1-data-read"], ["OB1", "OB2"])
            self.assertIn("RAS-weight-1-data-read", res["unmapped"])


class DecisionTable(unittest.TestCase):
    def preview(self, protection):
        cands, _ = build(protection)
        table = ras_weight_table(cands, "T", "p", "ANCHOR")
        page = DecisionTablePreview(table).page(size=100)
        return {(r["selections"]["weight"], r["selections"]["site"], r["selections"]["op"]): r["cells"][0]
                for r in page["rows"]}

    def test_defined_unknown_and_missing_cells(self):
        rows = self.preview(SECDED)
        cell = rows[("1", "data", "read")]
        self.assertEqual(cell["expectationCandidates"][0]["value"]["value"], "corrected")
        self.assertEqual(rows[("1", "data", "read")]["unverifiedRuleIds"], ["RAS-weight-1-data-read"])
        self.assertEqual(rows[("1", "data", "write")]["matchedRuleIds"], [])
        self.assertEqual(rows[("1", "data", "write")]["specificationState"], "unknown")
        self.assertEqual(rows[("3+", "data", "read")]["matchedRuleIds"], [])
        self.assertEqual(rows[("3+", "data", "read")]["specificationState"], "unknown")
        self.assertEqual(rows[("0", "check", "read")]["specificationState"], "unknown")

    def test_profile_difference_and_validation(self):
        self.assertEqual(self.preview(PARITY)[("1", "data", "read")]["expectationCandidates"][0]["value"]["value"],
                         "detected")
        cands, _ = build()
        with self.assertRaises(ValueError):
            ras_weight_table(cands, "T", "p", "")
        with self.assertRaises(ValueError):
            ras_weight_table([c for c in cands if c["axis"] != "weight"], "T", "p", "A")


if __name__ == "__main__":
    unittest.main()
