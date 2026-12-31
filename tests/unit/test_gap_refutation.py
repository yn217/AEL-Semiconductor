import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gap_refutation import refute

OCC = ["empty", "middle", "full"]
EXPECT = {f"{o}|{r}|{w}": f"exp-{o}-{r}-{w}" for o in OCC for r in (0, 1) for w in (0, 1)}
EXPECT["full|1|1"] = "wr_accept=0,rd_accept=1,occupancy=7"
REQ = dict(observable="occupancy", phase="post", checkerRef="CHK-O", expectedRef="EXP-O")
FULL_SIM = dict(occ="full", rd=1, wr=1)


def obligation(**kw):
    return dict(id="OB-007", variables=dict(occ=OCC, rd=[0, 1], wr=[0, 1]), expectations=dict(EXPECT),
                requiredCheckpoint=REQ, sourceRefs=["ANC-REQ-007"], scopeDigest="S", **kw)


def cp(assignments, status="approved", **kw):
    return dict(id="CP", status=status, assignments=assignments, obligationRef="OB-007", scopeDigest="S", **dict(REQ, **kw))


def all12():
    return [dict(occ=o, rd=r, wr=w) for o in OCC for r in (0, 1) for w in (0, 1)]


class GapRefutation(unittest.TestCase):
    def test_control_all_conditions_no_candidate_but_not_proof(self):
        r = refute(obligation(), [cp(all12())])
        self.assertEqual(r["verdict"], "no_candidate_in_scope")
        self.assertIn("not_a_completeness_proof", r["limitations"])

    def test_missing_full_simultaneous_detected(self):
        r = refute(obligation(), [cp([x for x in all12() if x != FULL_SIM])])
        self.assertEqual([w["assignment"] for w in r["witnesses"]], [FULL_SIM])
        w = r["witnesses"][0]
        self.assertEqual((w["kind"], r["judgment"], r["generator"]),
                         ("verification_gap", "candidate_unapproved", "deterministic_enumeration"))
        self.assertEqual(w["reachabilityStatus"], "not_run")
        self.assertEqual(w["expected"], EXPECT["full|1|1"])

    def test_unapproved_mapping_not_counted_as_covered(self):
        r = refute(obligation(), [cp(all12(), status="draft")])
        self.assertEqual(len(r["witnesses"]), 12)
        self.assertTrue(all(w["mappingUnresolved"] for w in r["witnesses"]))

    def test_wrong_observable_does_not_cover(self):
        r = refute(obligation(), [cp(all12(), observable="wr_accept")])
        self.assertEqual(len(r["witnesses"]), 12)
        self.assertEqual(r["checkpointReview"][0]["mismatchedFields"], ["observable"])
        self.assertFalse(r["checkpointReview"][0]["includedInCoverage"])
        self.assertEqual(r["sourceRefs"], ["ANC-REQ-007"])

    def test_checker_and_expected_reference_are_independent_of_generation(self):
        ob = obligation()
        ob["requiredCheckpoint"] = dict(REQ, checkerRef="CHK-1", expectedRef="SPEC-1")
        wrong = cp(all12(), checkerRef="CHK-2", expectedRef="SPEC-1")
        r = refute(ob, [wrong])
        self.assertEqual(len(r["witnesses"]), 12)
        self.assertEqual(r["checkpointReview"][0]["mismatchedFields"], ["checkerRef"])

    def test_tbd_expectation_goes_to_spec_queue(self):
        ob = obligation()
        ob["expectations"]["full|1|1"] = None
        r = refute(ob, [cp([x for x in all12() if x != FULL_SIM])])
        self.assertEqual(r["witnesses"], [])
        self.assertEqual(r["queue"][0]["kind"], "spec_gap")

    def test_empty_scope_and_bound_not_pass(self):
        self.assertEqual(refute(obligation(excluded=all12()), [])["verdict"], "scope_empty")
        self.assertEqual(refute(obligation(), [], bound=3)["verdict"], "unknown")
        huge = obligation()
        huge["variables"] = {str(i): [0, 1] for i in range(60)}
        result = refute(huge, [], bound=100)
        self.assertEqual(result["scope"]["size"], 2**60)
        self.assertEqual(result["solverStatus"], "unknown")


class MissingIndependentSourceTest(unittest.TestCase):
    def test_missing_requirement_basis_cannot_produce_refutation(self):
        ob = obligation()
        ob["sourceRefs"] = []
        result = refute(ob, [])
        self.assertEqual(result["verdict"], "unknown")
        self.assertEqual(result["witnesses"], [])
        self.assertIn("missing_independent_source", result["limitations"])


class IndependentCheckpointTest(unittest.TestCase):
    def test_missing_identity_and_wrong_scope_do_not_cover(self):
        missing = cp(all12())
        del missing["obligationRef"]
        stale = dict(cp(all12()), scopeDigest="old")
        for mapping in (missing, stale):
            result = refute(obligation(), [mapping])
            self.assertEqual(len(result["witnesses"]), 12)
            self.assertFalse(result["checkpointReview"][0]["includedInCoverage"])

    def test_global_checkpoint_budget(self):
        ob = obligation()
        ob["requiredCheckpoints"] = [dict(id="A", **REQ), dict(id="B", **REQ)]
        result = refute(ob, [], bound=20)
        self.assertEqual(result["verdict"], "unknown")
        self.assertEqual(result["unprocessedCheckpointRefs"], ["A", "B"])

    def test_full_occupancy_does_not_cover_pointer_or_memory(self):
        ob = obligation()
        ob["requiredCheckpoints"] = [dict(id="OCC", observable="occupancy", phase="post", checkerRef="CHK-O", expectedRef="EXP-O"),
                                     dict(id="PTR", observable="pointer", phase="post", checkerRef="CHK-P", expectedRef="EXP-P")]
        cps = [dict(id="C-O", requiredCheckpointRef="OCC", status="approved", observable="occupancy", phase="post",
                    checkerRef="CHK-O", expectedRef="EXP-O", assignments=all12(), obligationRef="OB-007", scopeDigest="S"),
               dict(id="C-P", requiredCheckpointRef="PTR", status="approved", observable="pointer", phase="post",
                    checkerRef="CHK-WRONG", expectedRef="EXP-P", assignments=all12(), obligationRef="OB-007", scopeDigest="S")]
        result = refute(ob, cps)
        self.assertEqual(len(result["witnesses"]), 12)
        self.assertTrue(all(w["missingCheckpointRefs"] == ["PTR"] for w in result["witnesses"]))
        self.assertEqual(result["checkpointReview"][1]["mismatchedFields"], ["checkerRef"])
        cps[1]["checkerRef"] = "CHK-P"
        self.assertEqual(refute(ob, cps)["verdict"], "no_candidate_in_scope")

    def test_foreign_obligation_and_invalid_mapping_never_cover(self):
        r = refute(obligation(), [dict(cp(all12()), obligationRef="OTHER"), cp([{}])])
        self.assertEqual(len(r["witnesses"]), 12)
        self.assertFalse(any(c["includedInCoverage"] for c in r["checkpointReview"]))

    def test_expected_reference_mismatch_does_not_cover(self):
        ob = obligation()
        ob["requiredCheckpoints"] = [dict(id="OCC", observable="occupancy", phase="post", checkerRef="CHK-O", expectedRef="EXP-O")]
        cps = [dict(id="C", requiredCheckpointRef="OCC", status="approved", observable="occupancy", phase="post",
                    checkerRef="CHK-O", expectedRef="EXP-X", assignments=all12(), obligationRef="OB-007", scopeDigest="S")]
        self.assertEqual(len(refute(ob, cps)["witnesses"]), 12)
        cps[0]["expectedRef"] = "EXP-O"
        self.assertEqual(refute(ob, cps)["verdict"], "no_candidate_in_scope")

    def test_incomplete_required_semantics_do_not_establish_coverage(self):
        ob = obligation()
        ob["requiredCheckpoints"] = [dict(id="C", observable="occupancy", phase="post")]
        result = refute(ob, [dict(cp(all12()), requiredCheckpointRef="C")])
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("incomplete_required_checkpoint_semantics", result["limitations"])

    def test_type_distinction_and_ambiguous_legacy_keys(self):
        ob = dict(id="O", variables={"a": [True, 1]}, expectations={"True": "E1", "1": "E2"},
                  requiredCheckpoint=dict(observable="o", phase="post", checkerRef="C", expectedRef="E"),
                  sourceRefs=["spec"], scopeDigest="S")
        result = refute(ob, [dict(id="C", status="approved", observable="o", phase="post", checkerRef="C",
                                  expectedRef="E", obligationRef="O", scopeDigest="S", assignments=[{"a": 1}])])
        self.assertEqual([w["assignment"] for w in result["witnesses"]], [{"a": True}])
        ob["variables"] = {"a": [1, "1"]}
        self.assertIn("ambiguous_assignment_key", refute(ob, [])["limitations"])


if __name__ == "__main__":
    unittest.main()
