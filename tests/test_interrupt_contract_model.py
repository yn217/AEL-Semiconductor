"""#340 / docs/45 §9.1 candidate types and #343 / §9.5 IRQ-D01..D05, 45-AT-03. Candidate contract, not an adopted schema."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import interrupt_model as im
import model_loader

U = {"state": "unknown"}


def common(rid, kind, **kw):
    return dict(schemaVersion=1, id=rid, kind=kind, snapshotId="S1", profileId="P1", instancePath=["top"],
                sourceAnchorRefs=["ANC-1"], lifecycle="draft", **kw)


def source(**kw):
    base = dict(triggerKind="level", polarity="active_high", domainRef=U, pendingRule="set_on_event",
                maskStage="before_pending", clearRule="w1c", priorityRef=U, routeRefs=["RT-1"])
    return common("INT-1", "InterruptSource", **dict(base, **kw))


def route(**kw):
    base = dict(sourceRef="INT-1", destinationRef=U, aggregationRule="or", domainCrossingRef={"state": "notApplicable"})
    return common("RT-1", "Route", **dict(base, **kw))


def exc(**kw):
    base = dict(cause="bus_error", reportingEvent="status.err", recoveryAction=U, sideEffects=[], priority=U)
    return common("EX-1", "ExceptionRule", **dict(base, **kw))


def codes(findings):
    return sorted(f["code"] for f in findings)


class Types(unittest.TestCase):
    def test_malformed_and_duplicate_records_cannot_resolve_routes(self):
        findings = im.check_set([{'kind': [] , 'id': []}, source(), source(), route()],
                                snapshot_id='S1', profile_id='P1', anchor_ids={'ANC-1'})
        self.assertIn('UNKNOWN_KIND', codes(findings))
        self.assertIn('DUPLICATE_ID', codes(findings))
        self.assertIn('SOURCE_REF_UNRESOLVED', codes(findings))

    def test_well_formed_records(self):
        for record in (source(), route(), exc(), exc(sideEffects={"state": "undefined"})):
            self.assertEqual(im.check_record(record), [])

    def test_missing_field_is_not_defaulted(self):
        for record, field in ((source(), "maskStage"), (route(), "aggregationRule"), (exc(), "priority")):
            del record[field]
            found = im.check_record(record)
            self.assertEqual([(f["code"], f["field"]) for f in found], [("MISSING_FIELD", field)])

    def test_bad_values(self):
        self.assertEqual(codes(im.check_record(source(triggerKind="pulse"))), ["BAD_FIELD"])
        self.assertEqual(codes(im.check_record(source(polarity=""))), ["BAD_FIELD"])
        self.assertEqual(codes(im.check_record(exc(priority=0))), ["BAD_FIELD"])        # 0 is not 'undefined'
        self.assertEqual(codes(im.check_record(route(destinationRef={"state": "none"}))), ["BAD_FIELD"])
        self.assertEqual(codes(im.check_record(source(extra=1))), ["BAD_FIELD"])
        self.assertEqual(codes(im.check_record(source(routeRefs={"state": "none"}))), ["BAD_FIELD"])
        self.assertEqual(im.check_record(source(routeRefs={"state": "unknown"})), [])
        self.assertEqual(im.check_record({"kind": "Pending"})[0]["code"], "UNKNOWN_KIND")
        self.assertEqual(im.check_record(None)[0]["code"], "UNKNOWN_KIND")

    def test_states_are_kept_apart(self):
        record = source(polarity={"state": "undefined"}, maskStage={"state": "notApplicable"}, clearRule=U)
        self.assertEqual(im.undetermined(record), {"unknown": ["domainRef", "clearRule", "priorityRef"],
                                                   "undefined": ["polarity"], "notApplicable": ["maskStage"]})


class CommonFields(unittest.TestCase):
    def record_schema(self):
        import json
        return json.loads(im.RECORD_SCHEMA_PATH.read_text(encoding="utf8"))

    def test_common_fields_match_record_schema(self):
        self.assertEqual(im.common_field_conformance(), [])

    def test_divergent_definition_is_detected(self):
        rs = self.record_schema()
        rs["$defs"]["id"]["pattern"] = "^[a-z]+$"
        rs["$defs"]["decisionTable"]["properties"]["lifecycle"]["enum"].append("retired")
        found = im.common_field_conformance(rs)
        self.assertEqual(sorted(f["field"] for f in found), ["id", "lifecycle"])

    def test_ids_follow_record_schema_pattern(self):
        import re
        pattern = self.record_schema()["$defs"]["id"]["pattern"]
        for record in (source(), route(), exc()):
            self.assertTrue(re.match(pattern, record["id"]))
            self.assertTrue(all(re.match(pattern, a) for a in record["sourceAnchorRefs"]))
        for bad in ("int-1", "1INT", "INT 1", ""):
            self.assertEqual(codes(im.check_record(dict(source(), id=bad))), ["BAD_FIELD"])
        self.assertEqual(codes(im.check_record(dict(source(), sourceAnchorRefs=["anc-1"]))), ["BAD_FIELD"])

    def test_instance_snapshot_profile_required_and_checked(self):
        for field in ("snapshotId", "profileId", "instancePath", "sourceAnchorRefs", "lifecycle"):
            record = source()
            del record[field]
            self.assertEqual([(f["code"], f["field"]) for f in im.check_record(record)], [("MISSING_FIELD", field)])
        self.assertEqual(codes(im.check_record(dict(source(), instancePath=[]))), ["BAD_FIELD"])
        self.assertEqual(codes(im.check_record(dict(source(), instancePath=["top", ""]))), ["BAD_FIELD"])
        self.assertEqual(codes(im.check_record(dict(source(), profileId="bad profile"))), ["BAD_FIELD"])
        self.assertEqual(codes(im.check_record(dict(source(), lifecycle="final"))), ["BAD_FIELD"])

    def test_anchor_cardinality_difference_is_reported_not_hidden(self):
        diff = im.anchor_cardinality_difference()
        self.assertEqual(diff["candidate"], 1)
        self.assertEqual(diff["differs"], diff["candidate"] != diff["record"])


class Sets(unittest.TestCase):
    def check(self, records, snapshot="S1", profile="P1", anchors=frozenset({"ANC-1"})):
        return im.check_set(records, snapshot_id=snapshot, profile_id=profile, anchor_ids=anchors)

    def test_consistent_set(self):
        self.assertEqual(self.check([source(), route(), exc()]), [])

    def test_snapshot_and_profile_mismatch(self):
        self.assertEqual(codes(self.check([source(), route()], snapshot="S2")), ["SNAPSHOT_MISMATCH"] * 2)
        self.assertEqual(codes(self.check([source(), route()], profile="P2")), ["PROFILE_MISMATCH"] * 2)

    def test_dangling_and_inconsistent_refs(self):
        self.assertEqual(codes(self.check([source()])), ["ROUTE_REF_UNRESOLVED"])
        self.assertEqual(codes(self.check([route()])), ["SOURCE_REF_UNRESOLVED"])
        self.assertEqual(codes(self.check([source(routeRefs=[]), route()])), ["ROUTE_NOT_LISTED_BY_SOURCE"])
        other = dict(source(routeRefs=[]), id="INT-2")
        self.assertEqual(codes(self.check([source(), route(sourceRef="INT-2"), other])),
                         ["ROUTE_NOT_LISTED_BY_SOURCE", "ROUTE_SOURCE_MISMATCH"])
        self.assertEqual(codes(self.check([source(domainRef="CLK-A"), route()])), ["REF_UNRESOLVED"])

    def test_duplicate_id(self):
        self.assertIn("DUPLICATE_ID", codes(self.check([exc(), exc()])))

    def test_retired_id_reuse_is_reported(self):
        found = im.check_set([source(), route()], snapshot_id="S1", profile_id="P1", anchor_ids={"ANC-1"},
                             retired_ids={"INT-1"})
        self.assertEqual(codes(found), ["ID_REUSED", "SOURCE_REF_UNRESOLVED"])
        self.assertEqual(self.check([source(), route()]), [])

    def test_loader_checks_candidate_records(self):
        found = model_loader.load_interrupt_candidate([source(), route()], snapshot_id="S1", profile_id="P1",
                                                      anchor_ids={"ANC-1"})
        self.assertEqual(found, [])
        found = model_loader.load_interrupt_candidate([source(), route()], snapshot_id="S2", profile_id="P1",
                                                      anchor_ids={"ANC-1"})
        self.assertEqual(codes(found), ["SNAPSHOT_MISMATCH"] * 2)

    def test_unresolved_source_anchor_is_reported(self):
        self.assertEqual(codes(self.check([dict(source(), sourceAnchorRefs=["ANC-9"]), route()])), ["REF_UNRESOLVED"])
        self.assertEqual(self.check([source(), route()], anchors=frozenset({"ANC-1"})), [])

    def test_unknown_route_refs_does_not_prove_missing_back_reference(self):
        self.assertEqual(self.check([source(routeRefs=U), route()]), [])
        self.assertIn("routeRefs", im.undetermined(source(routeRefs=U))["unknown"])


SRC = dict(id="S1", triggerKind="edge", pendingRule="set_on_event", maskStage="notify", clearRule="w1c", anchorRef="ANC-S1", span=dict(startLine=3, endLine=4))


class Semantics(unittest.TestCase):
    def test_d01_masked_notify_only_keeps_pending_without_irq(self):
        r = im.observe(SRC, False, True, True)
        self.assertEqual((r["pending"], r["irq"]), (True, False))

    def test_pending_stage_mask_suppresses_pending(self):
        r = im.observe(dict(SRC, maskStage="pending"), False, True, True)
        self.assertEqual((r["pending"], r["irq"]), (False, False))

    def test_d02_unmask_with_pending_raises_irq(self):
        r = im.observe(SRC, True, False, False)
        self.assertEqual((r["pending"], r["irq"]), (True, True))

    def test_d03_clear_and_set_without_priority_is_undefined(self):
        r = im.observe(SRC, True, False, True, clear=True)
        self.assertEqual((r["status"], r["pending"]), ("undefined", None))
        r = im.observe(dict(SRC, priority="sw_clear"), True, False, True, clear=True)
        self.assertEqual(r["pending"], False)

    def test_d04_level_renotify_undefined_unless_stated(self):
        self.assertEqual(im.level_renotify(dict(SRC, triggerKind="level"))["status"], "undefined")
        self.assertEqual(im.level_renotify(dict(SRC, triggerKind="level", clearRule="renotify"))["renotify"], True)
        self.assertEqual(im.level_renotify(SRC)["status"], "not_applicable")

    def test_d05_other_source_pending_kept(self):
        self.assertEqual(im.other_source_held({"S1": True, "S2": True}, "S1"), {"S1": False, "S2": True})

    def test_unknown_mask_stage_is_not_guessed(self):
        r = im.observe({k: v for k, v in SRC.items() if k != "maskStage"}, False, True, True)
        self.assertEqual((r["status"], r["pending"], r["irq"]), ("unknown", None, None))

    def test_clear_without_stated_clear_rule_is_not_a_verdict(self):
        for rule in (U, None):
            r = im.observe(dict(SRC, clearRule=rule), True, False, False, clear=True)
            self.assertEqual((r["status"], r["reason"], r["pending"]), ("unknown", "clearRule", None), rule)
        self.assertEqual(im.observe(dict(SRC, clearRule=U), True, False, False)["pending"], True)

    def test_unknown_pending_mask_or_event_is_not_a_verdict(self):
        for args in ((None, False, False), (True, None, False), (False, True, None)):
            r = im.observe(SRC, *args)
            self.assertEqual((r["status"], r["pending"], r["irq"]), ("unknown", None, None), args)

    def test_unknown_or_missing_pending_rule_is_not_a_verdict(self):
        for source in (dict(SRC, pendingRule=U), {k: v for k, v in SRC.items() if k != "pendingRule"}):
            r = im.observe(source, True, False, True)
            self.assertEqual((r["status"], r["reason"], r["pending"], r["irq"]), ("unknown", "pendingRule", None, None))

    def test_route_view_resolved_and_dangling(self):
        dest = dict(id="D1", anchorRef="ANC-D1")
        csr = dict(id="C1", anchorRef="ANC-C1")
        rows = im.route_view([SRC], [dict(id="R1", sourceRef="S1", destinationRef="D1", csrRef="C1"),
                                     dict(id="R2", sourceRef="S9", destinationRef="D1")], [csr], [dest])
        self.assertEqual(rows[0]["status"], "resolved")
        self.assertEqual(rows[0]["source"]["anchorRef"], "ANC-S1")
        self.assertEqual(rows[1]["status"], "unknown")
        self.assertEqual(rows[1]["missing"], [dict(kind="source", ref="S9")])
        self.assertFalse(rows[1]["csrDeclared"])

    def test_route_without_declared_csr_is_unknown(self):
        dest = dict(id="D1", anchorRef="ANC-D1")
        rows = im.route_view([SRC], [dict(id="R4", sourceRef="S1", destinationRef="D1")], [], [dest])
        self.assertEqual((rows[0]["status"], rows[0]["missing"], rows[0]["csrDeclared"]), ("unknown", [], False))

    def test_route_view_state_marker_reference_is_unknown(self):
        dest = dict(id="D1", anchorRef="ANC-D1")
        rows = im.route_view([SRC], [dict(id="R3", sourceRef="S1", destinationRef=U)], [], [dest])
        self.assertEqual(rows[0]["status"], "unknown")
        self.assertEqual(rows[0]["missing"], [dict(kind="destination", ref=U)])


if __name__ == "__main__":
    unittest.main()
