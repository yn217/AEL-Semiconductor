"""#351: docs/47 §9.2 power-sequence analysis rules on small provisional fixtures. Candidate contract."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import power_contract as pc


def spec(order, roles=pc.ROLES, **extra):
    events = [dict(id=r, role=r, anchorRef="ANC-" + r) for r in roles]
    return dict(snapshot="S1", profile="P1", events=events,
                order=[dict(before=a, after=b, anchorRef="ANC-%s-%s" % (a, b)) for a, b in order], **extra)


FULL = [("isolation", "save"), ("save", "clock_stop"), ("clock_stop", "power_off"), ("power_off", "power_good"),
        ("power_good", "restore"), ("restore", "reset"), ("reset", "accept_resume")]
FLIGHT = [dict(id="wr", expect="drain"), dict(id="rd", expect="abort"), dict(id="st", expect="retain")]


class PowerContract(unittest.TestCase):
    def test_duplicate_event_ids_do_not_resolve_order(self):
        constraints, findings = pc.extract_constraints(dict(
            events=[dict(id="a", role="save"), dict(id="a", role="restore"), dict(id="b", role="reset")],
            order=[dict(before="a", after="b")]))
        self.assertEqual(constraints, [])
        self.assertIn("DUPLICATE_EVENT", [f["code"] for f in findings])
        self.assertIn("UNRESOLVED_REF", [f["code"] for f in findings])

    def test_deep_order_cycle_and_invalid_records(self):
        edges = [dict(before=str(i), after=str(i + 1)) for i in range(1500)]
        edges.append(dict(before='1500', after='0'))
        cycles = pc.find_cycles(edges)
        self.assertEqual((len(cycles), len(cycles[0])), (1, 1502))
        self.assertTrue(pc.check_bundle([None, {'id': []}], 'S', 'P'))

    def test_full_order_is_determined_with_anchors(self):
        r = pc.analyze(spec(FULL, inFlight=FLIGHT))
        self.assertEqual(r["status"], "determined")
        self.assertEqual(len(r["constraints"]), 7)
        self.assertTrue(all("anchorRef" in c for c in r["constraints"]))
        self.assertEqual([f["expect"] for f in r["inFlight"]], ["drain", "abort", "retain"])

    def test_contradictory_order_is_a_cycle(self):
        r = pc.analyze(spec(FULL + [("accept_resume", "isolation")], inFlight=FLIGHT))
        self.assertEqual(r["status"], "conflict")
        self.assertEqual(len(r["cycles"]), 1)
        self.assertEqual(r["cycles"][0][0], r["cycles"][0][-1])

    def test_direct_two_node_cycle(self):
        r = pc.analyze(spec([("save", "restore"), ("restore", "save")], inFlight=FLIGHT))
        self.assertEqual(r["status"], "conflict")

    def test_missing_order_is_unknown_not_filled(self):
        r = pc.analyze(spec(FULL[:-1], inFlight=FLIGHT))
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(len(r["constraints"]), 6)

    def test_no_stated_order_yields_no_constraints(self):
        r = pc.analyze(spec([], inFlight=FLIGHT))
        self.assertEqual((r["status"], r["constraints"]), ("unknown", []))

    def test_missing_role_listed(self):
        roles = [x for x in pc.ROLES if x != "restore"]
        r = pc.analyze(spec([("isolation", "save")], roles=roles, inFlight=FLIGHT))
        self.assertEqual(r["missingRoles"], ["restore"])
        self.assertEqual(r["status"], "unknown")

    def test_unresolved_ref_and_unknown_role(self):
        s = spec(FULL, inFlight=FLIGHT)
        s["order"].append(dict(before="ghost", after="save"))
        s["events"].append(dict(id="x", role="whatever"))
        s["order"].append(dict(before="x", after="save"))
        r = pc.analyze(s)
        self.assertEqual({f["code"] for f in r["findings"]}, {"UNRESOLVED_REF", "UNKNOWN_ROLE"})
        self.assertEqual(r["status"], "unknown")

    def test_in_flight_undeclared_is_unknown(self):
        r = pc.analyze(spec(FULL, inFlight=[dict(id="wr"), dict(id="rd", expect="flush")]))
        self.assertEqual([f["expect"] for f in r["inFlight"]], ["unknown", "unknown"])
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(pc.analyze(spec(FULL))["status"], "unknown")

    def test_upf_and_measured_stay_separate_and_stale_on_change(self):
        ev = dict(upf=[dict(id="u1", snapshot="S1", profile="P1")],
                  measured=[dict(id="m1", snapshot="S0", profile="P1"), dict(id="m2", snapshot="S1", profile="P2")])
        r = pc.analyze(spec(FULL, inFlight=FLIGHT, evidence=ev))
        self.assertEqual([e["status"] for e in r["evidence"]["upf"]], ["current"])
        self.assertEqual([e["status"] for e in r["evidence"]["measured"]], ["stale", "stale"])
        self.assertEqual(r["status"], "determined")


S, P = "s" * 64, "prof"


def contract(**extra):
    base = {"snapshotId": S, "profileId": P,
            "domains": [{"id": "D1", "name": "CORE", "states": [
                {"id": "ST1", "supplyStatus": "off", "clockPolicy": "stopped", "resetPolicy": "asserted"},
                {"id": "ST2", "supplyStatus": "on"}]}, {"id": "D2", "states": []}],
            "steps": [{"id": "B", "domain": "D1", "action": "power_off", "after": ["A"]},
                      {"id": "A", "domain": "D1", "action": "isolate"}]}
    base.update(extra)
    return base


class PowerContractTests(unittest.TestCase):
    def test_tables_and_domain_label_with_color(self):
        v = pc.build_view(contract(), S, P)
        self.assertEqual([r["id"] for r in v["sequence"]], ["A", "B"])
        self.assertEqual(v["states"][0]["domainLabel"], "CORE")
        self.assertEqual(v["domains"][1]["label"], "D2")
        self.assertNotEqual(v["domains"][0]["colorIndex"], v["domains"][1]["colorIndex"])

    def test_missing_values_are_unknown_not_filled(self):
        v = pc.build_view(contract(), S, P)
        self.assertEqual(v["states"][1]["clockPolicy"], pc.UNKNOWN)
        self.assertEqual(sum(d["rule"] == "unknown-value" for d in v["diagnostics"]), 2)

    def test_cycle_and_unknown_reference(self):
        c = contract(steps=[{"id": "A", "domain": "D1", "action": "x", "after": ["B"]},
                            {"id": "B", "domain": "D1", "action": "y", "after": ["A", "Z"]}])
        v = pc.build_view(c, S, P)
        self.assertTrue(all(r["orderStatus"] == "cycle" for r in v["sequence"]))
        rules = {d["rule"] for d in v["diagnostics"]}
        self.assertEqual(rules & {"order-cycle", "unknown-reference"}, {"order-cycle", "unknown-reference"})

    def test_unknown_domain_and_missing_action(self):
        v = pc.build_view(contract(steps=[{"id": "A", "domain": "NOPE"}]), S, P)
        row = v["sequence"][0]
        self.assertEqual((row["domainLabel"], row["action"], row["colorIndex"]), ("unknown", "unknown", None))

    def test_version_mismatch_and_stale_evidence(self):
        with self.assertRaises(ValueError):
            pc.build_view(contract(), "t" * 64, P)
        with self.assertRaises(ValueError):
            pc.build_view(contract(), S, "other")
        ev = [{"id": "E1", "snapshotId": S, "profileId": P}, {"id": "E2", "snapshotId": "t" * 64, "profileId": P}]
        v = pc.build_view(contract(evidence=ev), S, P)
        self.assertEqual([e["status"] for e in v["evidence"]], ["current", "stale"])

    def test_not_applicable_is_kept_distinct(self):
        c = contract()
        c["domains"][0]["states"][1]["clockPolicy"] = pc.NOT_APPLICABLE
        v = pc.build_view(c, S, P)
        self.assertEqual(v["states"][1]["clockPolicy"], pc.NOT_APPLICABLE)

    def test_full_chain_is_numbered(self):
        c = contract(steps=[{"id": "A", "domain": "D1", "action": "x"},
                            {"id": "B", "domain": "D1", "action": "y", "after": ["A"]},
                            {"id": "C", "domain": "D1", "action": "z", "after": ["B"]}])
        rows = {r["id"]: r for r in pc.build_view(c, S, P)["sequence"]}
        self.assertEqual([(rows[i]["orderStatus"], rows[i]["orderNumber"]) for i in "ABC"],
                         [("ordered", 1), ("ordered", 2), ("ordered", 3)])

    def test_unordered_step_blocks_numbering_of_the_whole_sequence(self):
        c = contract(steps=[{"id": "A", "domain": "D1", "action": "x"},
                            {"id": "B", "domain": "D1", "action": "y", "after": ["A"]},
                            {"id": "C", "domain": "D1", "action": "z"}])
        view = pc.build_view(c, S, P)
        rows = {r["id"]: r for r in view["sequence"]}
        self.assertEqual({rows[i]["orderNumber"] for i in "ABC"}, {None})
        self.assertEqual({rows[i]["orderStatus"] for i in "ABC"}, {"unknown"})
        self.assertIn("order-unknown", {d["rule"] for d in view["diagnostics"]})

    def test_step_after_unresolved_reference_is_not_numbered(self):
        c = contract(steps=[{"id": "A", "domain": "D1", "action": "x", "after": ["Z"]},
                            {"id": "B", "domain": "D1", "action": "y", "after": ["A"]}])
        rows = {r["id"]: r for r in pc.build_view(c, S, P)["sequence"]}
        self.assertEqual({rows[i]["orderStatus"] for i in ("A", "B")}, {"unknown"})
        self.assertEqual({rows[i]["orderNumber"] for i in ("A", "B")}, {None})

    def test_independent_chains_are_not_numbered_by_id(self):
        c = contract(steps=[{"id": "A", "domain": "D1", "action": "x"}, {"id": "B", "domain": "D1", "action": "y", "after": ["A"]},
                            {"id": "C", "domain": "D1", "action": "z"}, {"id": "D", "domain": "D1", "action": "w", "after": ["C"]}])
        rows = pc.build_view(c, S, P)["sequence"]
        self.assertEqual({r["orderStatus"] for r in rows}, {"unknown"})
        self.assertEqual({r["orderNumber"] for r in rows}, {None})

    def test_numbering_stops_where_stated_order_is_ambiguous(self):
        c = contract(steps=[{"id": "A", "domain": "D1", "action": "x"}, {"id": "B", "domain": "D1", "action": "y", "after": ["A"]},
                            {"id": "C", "domain": "D1", "action": "z", "after": ["B"]},
                            {"id": "D", "domain": "D1", "action": "w", "after": ["B"]}])
        rows = {r["id"]: r for r in pc.build_view(c, S, P)["sequence"]}
        self.assertEqual({rows[i]["orderNumber"] for i in "ABCD"}, {None})
        self.assertEqual({rows[i]["orderStatus"] for i in "ABCD"}, {"unknown"})

    def test_evidence_layer_and_anchor_are_shown_and_unknown_layer_is_not_guessed(self):
        ev = [{"id": "E1", "snapshotId": S, "profileId": P, "kind": "upf", "layer": "spec_intent", "anchorRef": "ANC-1"},
              {"id": "E2", "snapshotId": S, "profileId": P, "kind": "rtl", "layer": "guess"}]
        rows = {e["id"]: e for e in pc.build_view(contract(evidence=ev), S, P)["evidence"]}
        self.assertEqual((rows["E1"]["layer"], rows["E1"]["anchorRef"]), ("spec_intent", "ANC-1"))
        self.assertEqual((rows["E2"]["layer"], rows["E2"]["anchorRef"]), (pc.UNKNOWN, None))

    def test_domain_color_palette_defined_for_both_themes(self):
        css = (Path(__file__).resolve().parents[2] / "viewer" / "styles" / "style.css").read_text(encoding="utf-8")
        for i in range(pc.PALETTE):
            self.assertIn('[data-domain-color="%d"]{--dc:var(--d%d)}' % (i, i), css)
            self.assertEqual(css.count("--d%d:#" % i), 2)
        self.assertIn("[data-domain-color]{color:var(--dc);box-shadow:inset 3px 0 var(--dc)}", css)


if __name__ == "__main__":
    unittest.main()
