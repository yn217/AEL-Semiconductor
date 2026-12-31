from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from interface_contract_exploration import explore, summarize, CATEGORIES, EXPECTATIONS, VARIANTS, PAIR_ORDERS

FULL = ["valid", "ready", "payload", "reset", "id", "response", "ordering"]


def channel(**kw):
    return dict(dict(id="CH0", profile="P", features=FULL), **kw)


class ExplorationTest(unittest.TestCase):
    def test_registration_checks_full_inventory_and_requires_profile(self):
        items = explore([channel()], 'P', registrations={'CH0:id': 'C1', 'CH0:reset': 'C2'},
                        known_combinations=iter(['C1', 'C2']))
        self.assertEqual(sum(i['status'] == 'registered' for i in items), 2)
        with self.assertRaises(ValueError):
            explore([dict(id='CH0')], None)

    def test_all_categories_listed_and_unexplored_by_default(self):
        items = explore([channel()], "P")
        self.assertEqual({i["category"] for i in items}, set(CATEGORIES))
        self.assertTrue(all(i["status"] == "unexplored" and not i["behaviorVerified"] for i in items))

    def test_expectations_separate_and_unknown_without_clause(self):
        clauses = {"valid_ready": {"accept": dict(value="valid&&ready", sourceAnchors=["A1"])}}
        item = explore([channel(clauses=clauses)], "P")[0]
        self.assertEqual(set(item["expectations"]), set(EXPECTATIONS))
        self.assertEqual(item["expectations"]["accept"]["status"], "stated")
        for kind in ("stability", "completion", "error"):
            self.assertEqual(item["expectations"][kind]["status"], "unknown")
            self.assertIsNone(item["expectations"][kind]["value"])

    def test_clause_without_anchor_stays_unknown(self):
        clauses = {"valid_ready": {"accept": dict(value="x", sourceAnchors=[])}}
        self.assertEqual(explore([channel(clauses=clauses)], "P")[0]["expectations"]["accept"]["status"], "unknown")

    def test_missing_feature_is_unknown_not_not_applicable(self):
        items = {i["category"]: i for i in explore([dict(id="C", profile="P", features=["valid", "ready"])], "P")}
        self.assertEqual(items["id"]["status"], "unknown")
        self.assertEqual(items["id"]["missingFeatures"], ["id"])
        self.assertEqual(items["valid_ready"]["status"], "unexplored")

    def test_not_applicable_requires_reason_and_anchor(self):
        with self.assertRaises(ValueError):
            explore([channel()], "P", not_applicable={"CH0:id": dict(reason="no ids", sourceAnchors="A")})
        with self.assertRaises(ValueError):
            explore([channel()], "P", registrations={"CH0:id": "C1"},
                    not_applicable={"CH0:id": dict(reason="no ids", sourceAnchors=["A"])})
        with self.assertRaises(ValueError):
            explore([channel()], "P", not_applicable={"CH0:id": dict(reason="", sourceAnchors=["A"])})
        with self.assertRaises(ValueError):
            explore([channel()], "P", not_applicable={"CH0:id": dict(reason="no ids", sourceAnchors=[])})
        items = explore([channel()], "P", not_applicable={"CH0:id": dict(reason="no ids", sourceAnchors=["A"])})
        self.assertEqual([i for i in items if i["category"] == "id"][0]["status"], "not_applicable")

    def test_registration_and_obligation_mapping(self):
        items = explore([channel()], "P", registrations={"CH0:reset": "COMB-1", "CH0:id": "COMB-2"},
                        obligations={"OB1"}, obligation_map={"CH0:reset": ["OB1"]})
        summary = summarize(items)
        self.assertEqual(summary["counts"]["registered"], 2)
        self.assertEqual(summary["unmapped"], ["CH0:id"])
        self.assertFalse(summary["complete"])

    def test_errors(self):
        with self.assertRaises(ValueError):
            explore([channel()], "OTHER")
        with self.assertRaises(ValueError):
            explore([channel(), channel()], "P")
        with self.assertRaises(ValueError):
            explore([dict(id="bad id", profile="P")], "P")
        with self.assertRaises(ValueError):
            explore([channel()], "P", obligation_map={"CH0:reset": ["NOPE"]})
        with self.assertRaises(ValueError):
            explore([channel()], "P", registrations={"CH9:reset": "C"})


class IntegrationTest(unittest.TestCase):
    def test_register_in_decision_table_and_map_to_obligations(self):
        from decision_table import interface_candidate_rows
        from coverage_report import map_interface_candidates_to_obligations
        na = {"CH0:id": dict(reason="no ids", sourceAnchors=["A"])}
        items = explore([channel()], "P", not_applicable=na)
        rows, regs = interface_candidate_rows("T1", "P", items)
        self.assertNotIn("CH0:id", regs)
        self.assertEqual(len(rows), len(items) - 1)
        self.assertTrue(all(r["verified"] is False and r["specificationState"] == "unknown" for r in rows))
        items = explore([channel()], "P", registrations=regs, not_applicable=na,
                        known_combinations={r["id"] for r in rows})
        self.assertEqual(summarize(items)["counts"]["registered"], len(rows))
        mapped = map_interface_candidates_to_obligations(
            items, {regs["CH0:reset"]: ["OB1"], regs["CH0:valid_ready"]: ["NOPE"]}, {"OB1"})
        self.assertEqual(mapped["obligationMap"], {"CH0:reset": ["OB1"]})
        self.assertEqual(mapped["counts"]["passed"], 0)
        final = explore([channel()], "P", registrations=regs, not_applicable=na,
                        obligations={"OB1"}, obligation_map=mapped["obligationMap"])
        self.assertNotIn("CH0:reset", summarize(final)["unmapped"])
        self.assertIn("CH0:valid_ready", summarize(final)["unmapped"])

    def test_unknown_candidates_are_not_registered(self):
        from decision_table import interface_candidate_rows
        items = explore([dict(id="C", profile="P", features=["valid", "ready"])], "P")
        _, regs = interface_candidate_rows("T1", "P", items)
        self.assertNotIn("C:id", regs)

    def test_registration_to_nonexistent_combination_rejected(self):
        with self.assertRaises(ValueError):
            explore([channel()], "P", registrations={"CH0:reset": "FAKE"}, known_combinations={"REAL"})


def ids(items, category=None):
    return [i["id"] for i in items if category is None or i["category"] == category]


class CombinationExpansionTest(unittest.TestCase):
    def test_each_category_expands_to_its_variants_with_bare_base_id(self):
        items = explore([channel()], "P")
        for category, variants in VARIANTS.items():
            if category == "multi_channel_order":
                continue
            got = ids(items, category)
            self.assertEqual(len(got), len(variants))
            self.assertEqual(got[0], "CH0:" + category)
            self.assertEqual([i["variant"] for i in items if i["category"] == category], list(variants))

    def test_valid_ready_covers_all_four_value_combinations(self):
        names = {i["variant"]: i for i in explore([channel()], "P") if i["category"] == "valid_ready"}
        self.assertEqual(set(names), {"valid_and_ready", "valid_only", "ready_only", "neither"})

    def test_payload_change_covers_change_and_stall_accept_idle(self):
        got = {i["variant"] for i in explore([channel()], "P") if i["category"] == "payload_change"}
        self.assertEqual(len(got), 6)
        self.assertIn("stall_changed", got)
        self.assertIn("idle_changed", got)

    def test_reset_and_id_and_response_variants(self):
        items = explore([channel()], "P")
        self.assertIn("CH0:reset:first_cycle_after_release", ids(items))
        self.assertIn("CH0:id:reused_id", ids(items))
        self.assertIn("CH0:response_reset:response_after_reset", ids(items))

    def test_request_stall_and_accept_next_request_combinations(self):
        items = explore([channel()], "P")
        self.assertIn("CH0:request_stall:no_request_stalled", ids(items))
        self.assertIn("CH0:accept_next_request", ids(items))
        self.assertIn("CH0:accept_next_request:no_next_request", ids(items))
        self.assertIn("CH0:accept_next_request:next_request_later_edge", ids(items))
        self.assertEqual(len([i for i in items if i["category"] == "request_stall"]), 4)

    def test_variant_inherits_missing_feature_as_unknown(self):
        items = explore([dict(id="C", profile="P", features=["valid", "ready"])], "P")
        reset = [i for i in items if i["category"] == "reset"]
        self.assertEqual(len(reset), len(VARIANTS["reset"]))
        self.assertTrue(all(i["status"] == "unknown" and i["missingFeatures"] == ["reset"] for i in reset))

    def test_pair_orders_only_between_channels_with_ordering(self):
        two = [channel(id="A"), channel(id="B")]
        pairs = [i for i in explore(two, "P") if "+" in i["channelId"]]
        self.assertEqual(sorted(i["variant"] for i in pairs), sorted(PAIR_ORDERS))
        self.assertTrue(all(i["id"] == "A+B:multi_channel_order:" + i["variant"] for i in pairs))
        self.assertEqual(len([i for i in explore([channel(id=c) for c in "ABC"], "P") if "+" in i["channelId"]]),
                         3 * len(PAIR_ORDERS))
        mixed = [i for i in explore([channel(id="A"), channel(id="B", features=["valid"])], "P")
                 if "+" in i["channelId"]]
        self.assertEqual(len(mixed), len(PAIR_ORDERS))
        self.assertTrue(all(i["status"] == "unknown" and i["missingFeatures"] == ["ordering"] for i in mixed))

    def test_pair_expectations_stay_unknown_without_clause(self):
        pairs = [i for i in explore([channel(id="A"), channel(id="B")], "P") if "+" in i["channelId"]]
        self.assertTrue(all(e["status"] == "unknown" for i in pairs for e in i["expectations"].values()))

    def test_variant_not_applicable_and_registration(self):
        na = {"CH0:reset:valid_during_reset": dict(reason="no valid in reset", sourceAnchors=["A"])}
        items = explore([channel()], "P", registrations={"CH0:reset": "C1"},
                        known_combinations={"C1"}, not_applicable=na)
        by_id = {i["id"]: i for i in items}
        self.assertEqual(by_id["CH0:reset:valid_during_reset"]["status"], "not_applicable")
        self.assertEqual(by_id["CH0:reset"]["status"], "registered")
        with self.assertRaises(ValueError):
            explore([channel()], "P", registrations={"CH0:reset:bogus": "C1"})

    def test_snapshot_must_match_each_channel(self):
        items = explore([channel(snapshot="S1")], "P", snapshot="S1")
        self.assertTrue(all(i["snapshot"] == "S1" for i in items))
        with self.assertRaises(ValueError):
            explore([channel(snapshot="S1")], "P", snapshot="S2")
        with self.assertRaises(ValueError):
            explore([channel()], "P", snapshot="S1")
        with self.assertRaises(ValueError):
            explore([channel(snapshot="S1")], "P")
        with self.assertRaises(ValueError):
            explore([channel()], "P", snapshot="bad snap")

    def test_source_anchors_and_review_state_are_carried(self):
        clauses = {"reset": {"accept": dict(value="x", sourceAnchors=["R1"])}}
        item = [i for i in explore([channel(clauses=clauses)], "P") if i["id"] == "CH0:reset"][0]
        self.assertEqual(item["sourceAnchors"], ["R1"])
        self.assertEqual(item["reviewState"], "unreviewed")

    def test_channel_id_length_boundary(self):
        self.assertEqual(explore([channel(id="a" * 128)], "P")[0]["id"], "a" * 128 + ":valid_ready")
        with self.assertRaises(ValueError):
            explore([channel(id="a" * 129)], "P")

    def test_category_clause_applies_only_to_base_variant(self):
        clauses = {"valid_ready": {"accept": dict(value="valid&&ready", sourceAnchors=["A1"])}}
        by_id = {i["id"]: i for i in explore([channel(clauses=clauses)], "P")}
        self.assertEqual(by_id["CH0:valid_ready"]["expectations"]["accept"]["status"], "stated")
        for variant in ("valid_only", "ready_only", "neither"):
            expectation = by_id["CH0:valid_ready:" + variant]["expectations"]["accept"]
            self.assertEqual(expectation["status"], "unknown")
            self.assertIsNone(expectation["value"])

    def test_variant_clause_keyed_by_variant_name(self):
        clauses = {"valid_ready": {"neither": {"accept": dict(value="none", sourceAnchors=["N1"])}}}
        by_id = {i["id"]: i for i in explore([channel(clauses=clauses)], "P")}
        self.assertEqual(by_id["CH0:valid_ready:neither"]["expectations"]["accept"]["value"], "none")
        self.assertEqual(by_id["CH0:valid_ready"]["expectations"]["accept"]["status"], "unknown")

    def test_pair_clause_by_order_and_unknown_otherwise(self):
        pair_clauses = {"A+B": {"first_before_second": {"accept": dict(value="A first", sourceAnchors=["O1"])}}}
        by_id = {i["id"]: i for i in explore([channel(id="A"), channel(id="B")], "P", pair_clauses=pair_clauses)}
        self.assertEqual(by_id["A+B:multi_channel_order:first_before_second"]["expectations"]["accept"]["value"],
                         "A first")
        self.assertEqual(by_id["A+B:multi_channel_order:second_before_first"]["expectations"]["accept"]["status"],
                         "unknown")

    def test_candidate_carries_profile(self):
        items = explore([channel()], "P")
        self.assertTrue(all(i["profile"] == "P" for i in items))

    def test_interface_rows_carry_profile_snapshot_anchor_and_review_state(self):
        from decision_table import interface_candidate_rows
        clauses = {"reset": {"accept": dict(value="x", sourceAnchors=["R1"])}}
        items = explore([channel(snapshot="S1", clauses=clauses)], "P", snapshot="S1")
        rows, _ = interface_candidate_rows("T1", "P", items)
        row = [r for r in rows if r["candidateId"] == "CH0:reset"][0]
        self.assertEqual((row["profileId"], row["snapshot"], row["sourceAnchors"], row["reviewState"]),
                         ("P", "S1", ["R1"], "unreviewed"))


if __name__ == "__main__":
    unittest.main()
