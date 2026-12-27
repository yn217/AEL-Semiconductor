from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from transaction_ordering import CATEGORIES, CASE_IDS, register_candidates, map_obligations, summarize, stale_candidates

A = ["ANCHOR-1"]
NOT_APPLICABLE_CASE = "reset_x_stall.reset_after_stall"


def reg(**kw):
    return register_candidates("TC1", "P1", "snap1", **kw)


def vo(oid, **kw):
    record = dict(id=oid, kind="VerificationObligation", profileId="P1", snapshotId="snap1")
    record.update(kw)
    return record


def all_applicable_explored(except_case=None):
    decl = {c: dict(applicability="applicable") for c in CASE_IDS if c != except_case}
    explored = {c: "EV-" + c for c in CASE_IDS if c != except_case}
    return dict(declarations=decl, explored=explored)


class OrderingExplorationTest(unittest.TestCase):
    def test_all_conditions_default_to_unknown(self):
        rows = reg()
        self.assertEqual([r["id"] for r in rows], ["TC1:" + c for c in CASE_IDS])
        self.assertEqual({r["category"] for r in rows}, set(CATEGORIES))
        self.assertEqual(len(rows), 17)
        self.assertTrue(all(r["applicability"] == "unknown" and r["progress"] == "not_started" for r in rows))
        self.assertTrue(all(r["instanceScope"] == "unknown" and r["approvalState"] == "unapproved" for r in rows))

    def test_unexplored_differs_from_excluded(self):
        rows = reg(declarations={"timeout.response_before_timeout": dict(applicability="applicable"),
                                 NOT_APPLICABLE_CASE: dict(applicability="not_applicable", sourceAnchors=A)})
        by = {r["id"]: r for r in rows}
        self.assertEqual(by["TC1:timeout.response_before_timeout"]["progress"], "unexplored")
        self.assertEqual(by["TC1:" + NOT_APPLICABLE_CASE]["progress"], "excluded")
        s = summarize(map_obligations(rows, []), "P1", "snap1")
        self.assertEqual((s["unexplored"], s["notApplicable"], s["unknown"]), (1, 1, 15))
        self.assertFalse(s["complete"])

    def test_exclusion_without_basis_rejected(self):
        with self.assertRaises(ValueError):
            reg(declarations={"timeout.response_before_timeout": dict(applicability="not_applicable")})
        with self.assertRaises(ValueError):
            reg(declarations={"timeout.response_before_timeout": dict(applicability="not_applicable", sourceAnchors=[])})

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            reg(declarations={"timeout": dict(applicability="applicable")})  # category, not a condition
        with self.assertRaises(ValueError):
            reg(declarations={"timeout.bogus": dict(applicability="applicable")})
        with self.assertRaises(ValueError):
            reg(declarations={"timeout.response_before_timeout": dict(applicability="maybe")})
        with self.assertRaises(ValueError):
            reg(explored={"timeout.response_before_timeout": "EV-1"})  # unknown applicability cannot be explored
        with self.assertRaises(ValueError):
            reg(declarations={"timeout.response_before_timeout": dict(applicability="applicable")},
                explored={"timeout.response_before_timeout": ""})
        with self.assertRaises(ValueError):
            reg(declarations={"timeout.response_before_timeout": dict(applicability="applicable", instanceScope=3)})
        with self.assertRaises(ValueError):
            register_candidates("bad id", "P1", "s")
        with self.assertRaises(ValueError):
            register_candidates("TC1", "P1", "")

    def test_exploration_requires_evidence_and_keeps_instance_scope(self):
        rows = reg(declarations={"timeout.response_before_timeout": dict(applicability="applicable",
                                                                         instanceScope="port0")},
                   explored={"timeout.response_before_timeout": "RUN-7"})
        by = {r["id"]: r for r in rows}
        self.assertEqual((by["TC1:timeout.response_before_timeout"]["progress"],
                          by["TC1:timeout.response_before_timeout"]["evidenceRef"],
                          by["TC1:timeout.response_before_timeout"]["instanceScope"]), ("explored", "RUN-7", "port0"))
        self.assertEqual(by["TC1:timeout.response_after_timeout"]["evidenceRef"], None)

    def test_obligation_mapping_is_explicit_and_profile_local(self):
        rows = reg(**all_applicable_explored())
        obs = [vo("OB1", orderingCategories=["timeout"]),
               vo("OLD", snapshotId="snap0", orderingCategories=["timeout"]),
               dict(id="OB2", kind="VerificationObligation", profileId="P2", orderingCategories=["order_inversion"]),
               dict(id="timeout-named", kind="VerificationObligation", profileId="P1", snapshotId="snap1")]
        by = {r["id"]: r for r in map_obligations(rows, obs)}
        self.assertEqual(by["TC1:timeout.response_before_timeout"]["obligationIds"], ["OB1"])
        self.assertEqual(by["TC1:order_inversion.different_id"]["obligationMapping"], "unmapped")
        with self.assertRaises(ValueError):
            map_obligations(rows, [vo("OB3", orderingCategories=["nope"])])

    def test_deprecated_and_non_obligation_records_do_not_map(self):
        rows = reg(**all_applicable_explored())
        obs = [vo("OBD", lifecycle="deprecated", orderingCategories=["timeout"]),
               dict(id="PAT", kind="VerificationPattern", profileId="P1", snapshotId="snap1",
                    orderingCategories=["timeout"])]
        s = summarize(map_obligations(rows, obs), "P1", "snap1")
        self.assertEqual(s["unmappedObligations"], 17)
        self.assertFalse(s["complete"])

    def test_complete_only_when_explored_or_excluded_and_mapped(self):
        decl = {c: dict(applicability="applicable") for c in CASE_IDS if c != NOT_APPLICABLE_CASE}
        decl[NOT_APPLICABLE_CASE] = dict(applicability="not_applicable", sourceAnchors=A)
        explored = {c: "EV" for c in CASE_IDS if c != NOT_APPLICABLE_CASE}
        rows = reg(declarations=decl, explored=explored)
        obs = [vo("OB1", orderingCategories=list(CATEGORIES))]
        self.assertTrue(summarize(map_obligations(rows, obs), "P1", "snap1")["complete"])
        self.assertFalse(summarize(map_obligations(rows, []), "P1", "snap1")["complete"])

    def test_profile_or_snapshot_change_marks_stale(self):
        rows = reg()
        self.assertEqual(stale_candidates(rows, "P1", "snap1"), [])
        self.assertEqual(len(stale_candidates(rows, "P1", "snap2")), 17)
        self.assertEqual(len(stale_candidates(rows, "P2", "snap1")), 17)

    def test_completed_summary_becomes_incomplete_on_version_change(self):
        rows = map_obligations(reg(**all_applicable_explored()), [vo("OB1", orderingCategories=list(CATEGORIES))])
        self.assertTrue(summarize(rows, "P1", "snap1")["complete"])
        s = summarize(rows, "P1", "snap2")
        self.assertFalse(s["complete"])
        self.assertEqual(s["stale"], 17)

    def test_reachability_and_expected_definition_are_independent_fields(self):
        rows = reg(declarations={"timeout.response_before_timeout": dict(applicability="applicable",
                                                                         reachability="unreachable",
                                                                         expectedDefinition="defined")})
        by = {r["id"]: r for r in rows}
        row = by["TC1:timeout.response_before_timeout"]
        self.assertEqual((row["applicability"], row["reachability"], row["expectedDefinition"], row["progress"]),
                         ("applicable", "unreachable", "defined", "unexplored"))
        self.assertEqual((by["TC1:timeout.response_after_timeout"]["reachability"],
                          by["TC1:timeout.response_after_timeout"]["expectedDefinition"]), ("unknown", "unknown"))
        with self.assertRaises(ValueError):
            reg(declarations={"timeout.response_before_timeout": dict(applicability="applicable", reachability="maybe")})
        with self.assertRaises(ValueError):
            reg(declarations={"timeout.response_before_timeout": dict(applicability="applicable",
                                                                      expectedDefinition="guessed")})


class RegistrationTest(unittest.TestCase):
    def rows(self):
        decl = {"timeout.response_before_timeout": dict(applicability="applicable"),
                "retry_x_response.same_time": dict(applicability="applicable"),
                "reset_x_stall.reset_during_stall": dict(applicability="applicable"),
                "multiple_in_flight.same_id": dict(applicability="not_applicable", sourceAnchors=A)}
        return reg(declarations=decl, explored={"retry_x_response.same_time": "EV-1"})

    def test_default_registers_all_unknown_conditions(self):
        from decision_table import ordering_candidate_rows
        rows, regs = ordering_candidate_rows("T1", "P1", "snap1", reg())
        self.assertEqual(len(regs), 17)
        self.assertEqual(len({r["id"] for r in rows}), 17)
        self.assertTrue(all(r["specificationState"] == "unknown" for r in rows))

    def test_registers_unexplored_unknown_and_maps_obligations(self):
        from decision_table import ordering_candidate_rows
        from coverage_report import map_ordering_candidates_to_obligations
        rows, regs = ordering_candidate_rows("T1", "P1", "snap1", self.rows())
        self.assertNotIn("TC1:retry_x_response.same_time", regs)
        self.assertNotIn("TC1:multiple_in_flight.same_id", regs)
        self.assertIn("TC1:timeout.response_after_timeout", regs)
        self.assertEqual(len(regs), 15)
        self.assertEqual(len({r["id"] for r in rows}), len(rows))
        self.assertTrue(all(r["verified"] is False and r["specificationState"] == "unknown" for r in rows))
        result = map_ordering_candidates_to_obligations(
            regs, {"TC1:timeout.response_before_timeout": ["OB-1"]}, [vo("OB-1")], "P1", "snap1")
        states = {r["candidateId"]: r["obligationState"] for r in result["rows"]}
        self.assertEqual(states["TC1:timeout.response_before_timeout"], "mapped")
        self.assertEqual(states["TC1:reset_x_stall.reset_during_stall"], "unmapped")
        self.assertEqual((result["counts"]["evaluated"], result["counts"]["passed"]), (0, 0))

    def test_stale_conditions_are_registered_again(self):
        from decision_table import ordering_candidate_rows
        _, stale_regs = ordering_candidate_rows("T1", "P1", "snap2", self.rows())
        self.assertIn("TC1:retry_x_response.same_time", stale_regs)
        self.assertIn("TC1:multiple_in_flight.same_id", stale_regs)

    def test_dangling_deprecated_and_unregistered_mapping(self):
        from decision_table import ordering_candidate_rows
        from coverage_report import map_ordering_candidates_to_obligations
        _, regs = ordering_candidate_rows("T1", "P1", "snap1", self.rows())
        mapping = {"TC1:timeout.response_before_timeout": ["OB-1"]}
        self.assertEqual(map_ordering_candidates_to_obligations(regs, mapping, [], "P1", "snap1")["counts"]["mapped"], 0)
        self.assertEqual(map_ordering_candidates_to_obligations(
            regs, mapping, [vo("OB-1", lifecycle="deprecated")], "P1", "snap1")["counts"]["mapped"], 0)
        with self.assertRaises(ValueError):
            map_ordering_candidates_to_obligations(regs, {"TC1:none": ["OB-1"]}, [vo("OB-1")], "P1", "snap1")

    def test_obligation_of_other_snapshot_does_not_map(self):
        from decision_table import ordering_candidate_rows
        from coverage_report import map_ordering_candidates_to_obligations
        _, regs = ordering_candidate_rows("T1", "P1", "snap1", self.rows())
        mapping = {"TC1:timeout.response_before_timeout": ["OLD"]}
        result = map_ordering_candidates_to_obligations(regs, mapping, [vo("OLD", snapshotId="snap0")], "P1", "snap1")
        self.assertEqual(result["counts"]["mapped"], 0)

    def test_plan_places_unprocessed_rows_in_pages(self):
        from interaction_cases import plan_ordering_candidates
        plan = plan_ordering_candidates("T1", "TC1", "P1", "snap1", reg(), page_size=5)
        self.assertEqual(len(plan["rows"]), 17)
        self.assertEqual(len(plan["registrations"]), 17)
        self.assertEqual(len(plan["queue"]), 5)
        self.assertFalse(plan["behaviorVerified"])

    def test_row_keeps_version_scope_anchor_and_approval(self):
        from decision_table import ordering_candidate_rows
        decl = {"timeout.response_before_timeout": dict(applicability="applicable", sourceAnchors=A,
                                                        instanceScope="port0")}
        rows, _ = ordering_candidate_rows("T1", "P1", "snap1", reg(declarations=decl))
        row = {r["candidateId"]: r for r in rows}["TC1:timeout.response_before_timeout"]
        self.assertEqual((row["profileId"], row["snapshot"], row["instanceScope"], row["sourceAnchors"],
                          row["approvalState"]), ("P1", "snap1", "port0", A, "unapproved"))

    def test_interaction_candidates_for_34_are_unverified_and_unknown_timing(self):
        from interaction_cases import plan_ordering_candidates
        plan = plan_ordering_candidates("T1", "TC1", "P1", "snap1", reg())
        self.assertEqual(len(plan["interactions"]), 17)
        self.assertTrue(all(i["timing"] == "unknown" and i["resource"] == "unknown" and
                            i["behaviorVerified"] is False for i in plan["interactions"]))
        self.assertEqual({i["id"] for i in plan["interactions"]}, {r["id"] for r in plan["rows"]})

    def test_interaction_excludes_not_applicable_on_current_version(self):
        from interaction_cases import plan_ordering_candidates
        decl = {NOT_APPLICABLE_CASE: dict(applicability="not_applicable", sourceAnchors=A)}
        plan = plan_ordering_candidates("T1", "TC1", "P1", "snap1", reg(declarations=decl))
        self.assertEqual(len(plan["interactions"]), 16)

    def test_loaded_contract_registers_its_own_version(self):
        from transaction_ordering import register_loaded_contract
        loaded = {"TC1": dict(kind="TransactionContract", profileId="P1", baseSnapshotId="snap1")}
        rows = register_loaded_contract(loaded, "TC1")
        self.assertEqual(len(rows), 17)
        self.assertTrue(all(r["profileId"] == "P1" and r["snapshot"] == "snap1" for r in rows))

    def test_loaded_contract_rejects_unknown_or_non_contract(self):
        from transaction_ordering import register_loaded_contract
        loaded = {"TC1": dict(kind="OrderingRule", profileId="P1", baseSnapshotId="snap1")}
        with self.assertRaises(ValueError):
            register_loaded_contract(loaded, "TC1")
        with self.assertRaises(ValueError):
            register_loaded_contract(loaded, "TC9")


if __name__ == "__main__":
    unittest.main()
