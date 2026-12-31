import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import interface_contract  # noqa: E402
import model_loader  # noqa: E402

HEAD = dict(schemaVersion=1, revision=1, lifecycle="draft", profileId="default",
            baseSnapshotId="SNAP-1")


def rec(kind, rid, **kw):
    out = dict(HEAD, kind=kind, id=rid)
    if kind != "Clause":
        out["sourceAnchorRefs"] = ["A-1"]
    out.update(kw)
    return out


def endpoint(rid, inst, direction="output", **kw):
    fields = dict(instanceRef=inst, portRef="P-DATA", direction=direction, typeRef=None,
                  domainRefs=[], role=None, width=None, signedness=None, slice=None,
                  protocolVersion=None)
    return rec("Endpoint", rid, **{**fields, **kw})


def bundle():
    return [
        rec("InterfaceDefinition", "IF-RV", protocolRef="PROTO-RV", version="1",
            roles=["producer", "consumer"], channelRefs=["CH-1"]),
        rec("Channel", "CH-1", payloadRefs=["PAY-1"], acceptPredicate=None, stabilityRule=None,
            idScope=None, orderingRef=None, outstandingLimit=None, errorPolicy=None),
        endpoint("EP-A", "INST-A"),
        endpoint("EP-B", "INST-B", "input"),
        rec("Binding", "BND-1", producerRef="EP-A", consumerRef="EP-B",
            bitMappings=[dict(producerSlice=dict(msb=31, lsb=0), consumerSlice=dict(msb=31, lsb=0))],
            adapterRef=None, tieOff=None, unconnectedReason=None),
        rec("Clause", "CL-1", clauseKind="guarantee", endpointRef="EP-A", predicateRef="PRED-1",
            eventRef=None, sourceAnchors=["A-1"]),
    ]


def wired_rows(width_b=8, version_a="1.0", version_b="1.0"):
    rows = bundle()
    rows[2].update(width=8, domainRefs=["CLK-A"], protocolVersion=version_a)
    rows[3].update(width=width_b, domainRefs=["CLK-A"], protocolVersion=version_b)
    rows[4]["bitMappings"] = [dict(producerSlice=dict(msb=7, lsb=0), consumerSlice=dict(msb=7, lsb=0))]
    return rows


class InterfaceContractModelTest(unittest.TestCase):
    def test_protocol_metadata_must_match_version_and_scope(self):
        protocols = {r: {} for r in ('PROTO-RV', 'PAY-1', 'PRED-1')}
        protocols['PROTO-RV'] = dict(kind='Protocol', version='1', profileId='default', baseSnapshotId='SNAP-1')
        self.assertEqual(model_loader.check_interface_contracts(bundle(), external_ids=protocols), [])
        protocols['PROTO-RV']['version'] = '2'
        self.assertTrue(any('protocol version or scope differs' in msg for _, msg in
                            model_loader.check_interface_contracts(bundle(), external_ids=protocols)))

    def test_valid_bundle(self):
        self.assertEqual(model_loader.check_interface_contracts(bundle()), [])

    def test_same_name_instances_stay_distinct(self):
        rows = bundle() + [endpoint("EP-C", "INST-C")]
        self.assertEqual(model_loader.check_interface_contracts(rows), [])
        self.assertNotEqual(rows[2]["instanceRef"], rows[-1]["instanceRef"])

    def test_unknown_values_are_null_not_defaulted(self):
        row = bundle()[1]
        del row["stabilityRule"]
        with self.assertRaises(ValueError):
            model_loader.validate_interface_contract(row)

    def test_clause_kind_rejected(self):
        row = bundle()[-1]
        row["clauseKind"] = "preference"
        with self.assertRaises(ValueError):
            model_loader.validate_interface_contract(row)

    def test_missing_anchor_rejected(self):
        for index in (0, 1, 2, 4):
            row = bundle()[index]
            row["sourceAnchorRefs"] = []
            with self.assertRaises(ValueError):
                model_loader.validate_interface_contract(row)
        row = bundle()[-1]
        row["sourceAnchors"] = []
        with self.assertRaises(ValueError):
            model_loader.validate_interface_contract(row)

    def test_boundaries(self):
        row = bundle()[1]
        for bad in (0, -1, 1.5, "2"):
            row2 = copy.deepcopy(row)
            row2["outstandingLimit"] = bad
            with self.assertRaises(ValueError):
                model_loader.validate_interface_contract(row2)
        row["outstandingLimit"] = 1
        model_loader.validate_interface_contract(row)
        bind = bundle()[4]
        bind["bitMappings"][0]["producerSlice"]["lsb"] = -1
        with self.assertRaises(ValueError):
            model_loader.validate_interface_contract(bind)

    def test_unknown_field_and_kind_rejected(self):
        row = bundle()[2]
        row["priority"] = 1
        with self.assertRaises(ValueError):
            model_loader.validate_interface_contract(row)
        with self.assertRaises(ValueError):
            model_loader.validate_interface_contract(dict(bundle()[2], kind="Wire"))

    def test_unconnected_binding_allowed_with_reason(self):
        row = bundle()[4]
        row.update(consumerRef=None, unconnectedReason="reserved", tieOff=dict(value="1'b0"))
        model_loader.validate_interface_contract(row)

    def test_profile_or_snapshot_mismatch(self):
        for field, value in (("profileId", "other"), ("baseSnapshotId", "SNAP-2")):
            rows = bundle()
            rows[2][field] = value
            problems = model_loader.check_interface_contracts(rows)
            self.assertTrue(any("mix" in p[1] for p in problems), field)

    def test_dangling_and_wrong_kind_refs(self):
        rows = bundle()
        rows[4]["consumerRef"] = "EP-MISSING"
        rows[0]["channelRefs"] = ["EP-A"]
        text = " ".join(p[1] for p in model_loader.check_interface_contracts(rows))
        self.assertIn("EP-MISSING", text)
        self.assertIn("channelRefs", text)

    def test_duplicate_id(self):
        rows = bundle() + [endpoint("EP-A", "INST-Z")]
        self.assertTrue(any("duplicate" in p[1] for p in model_loader.check_interface_contracts(rows)))

    def test_common_id_rules_pinned(self):
        # docs/19 s3: IDs unique and never reused; docs/89 s8.2: layer-local id.
        # Neither doc fixes a character pattern; the candidate schema is stricter
        # than record.schema.json and that difference is a recorded decision.
        for bad in ("ep-a", "EP A", "1EP", "", "EP.A", "EP_Ä"):
            with self.assertRaises(ValueError, msg=bad):
                model_loader.validate_interface_contract(dict(bundle()[2], id=bad))
        for good in ("EP-A", "EP_A", "E1"):
            model_loader.validate_interface_contract(dict(bundle()[2], id=good))
        for bad in ("", "a b", "x/y"):
            with self.assertRaises(ValueError, msg=bad):
                model_loader.validate_interface_contract(dict(bundle()[2], profileId=bad))
        with self.assertRaises(ValueError):
            model_loader.validate_interface_contract(dict(bundle()[2], baseSnapshotId=""))

    def test_anchor_refs_use_common_id_and_are_unique(self):
        for bad in (["a-1"], ["A-1", "A-1"]):
            with self.assertRaises(ValueError):
                model_loader.validate_interface_contract(dict(bundle()[2], sourceAnchorRefs=bad))
        with self.assertRaises(ValueError):
            model_loader.validate_interface_contract(dict(bundle()[-1], sourceAnchors=["a-1"]))

    def test_instance_ref_is_instance_not_definition_name(self):
        row = dict(bundle()[2], instanceRef="")
        with self.assertRaises(ValueError):
            model_loader.validate_interface_contract(row)

    def test_schema_version_and_endpoint_shape_rejected(self):
        for bad in (dict(schemaVersion=2), dict(width=0), dict(signedness="maybe")):
            with self.assertRaises(ValueError, msg=str(bad)):
                model_loader.validate_interface_contract(dict(bundle()[2], **bad))

    def test_instance_and_anchor_refs_resolve_when_known(self):
        self.assertEqual(model_loader.check_interface_contracts(
            bundle(), instance_ids={"INST-A", "INST-B"}, anchor_ids={"A-1"}), [])
        text = " ".join(p[1] for p in model_loader.check_interface_contracts(
            bundle(), instance_ids={"INST-A"}, anchor_ids={"A-9"}))
        self.assertIn("EP-B.instanceRef: INST-B does not resolve", text)
        self.assertIn("EP-A.sourceAnchorRefs: A-1 does not resolve", text)
        self.assertIn("CL-1.sourceAnchors: A-1 does not resolve", text)

    def test_candidate_records_reach_analysis(self):
        rows = wired_rows()
        self.assertEqual(model_loader.check_interface_contracts(rows), [])
        model = interface_contract.from_candidate_records(rows)
        self.assertEqual(model["clauses"][0]["kind"], "guarantee")
        result = interface_contract.analyze(model)["results"][0]
        findings = {f["check"]: f for f in result["findings"]}
        self.assertEqual([findings[c]["status"] for c in ("direction", "width", "bitMapping", "domain", "profile",
                                                           "protocolVersion")],
                         ["ok", "ok", "ok", "ok", "ok", "ok"])
        self.assertEqual(findings["contract"]["reason"], "clause_missing")
        self.assertEqual(result["status"], "unknown")

    def test_width_mismatch_without_adapter_is_mismatch(self):
        result = interface_contract.analyze(
            interface_contract.from_candidate_records(wired_rows(width_b=16)))["results"][0]
        width = next(f for f in result["findings"] if f["check"] == "width")
        self.assertEqual((width["status"], width["reason"]), ("mismatch", "width_conversion_contract_missing"))
        self.assertEqual(result["status"], "mismatch")

    def test_protocol_version_difference_is_mismatch_and_absence_is_unknown(self):
        def status(version_a, version_b):
            result = interface_contract.analyze(
                interface_contract.from_candidate_records(wired_rows(version_a=version_a, version_b=version_b)))
            return next(f for f in result["results"][0]["findings"] if f["check"] == "protocolVersion")["status"]

        self.assertEqual(status("1.0", "2.0"), "mismatch")
        self.assertEqual(status("1.0", None), "unknown")
        self.assertEqual(status("1.0", "1.0"), "ok")

    def test_compatibility_needs_matching_profile_and_snapshot(self):
        g = dict(predicate="P", domain="CLK", profile="p1", snapshot="s1", event="e1", lifecycle="approved")
        self.assertEqual(interface_contract.compatibility(g, dict(g))["verdict"], "compatible")
        for key in ("profile", "snapshot"):
            differs = dict(g, **{key: "other"})
            self.assertEqual(interface_contract.compatibility(g, differs)["verdict"], "unknown", key)
            missing = {k: v for k, v in g.items() if k != key}
            self.assertEqual(interface_contract.compatibility(g, missing)["basis"],
                             "profile_or_snapshot_unknown_or_differs", key)

    def test_identical_predicate_requires_approved_clauses(self):
        g = dict(predicate="P", domain="CLK", profile="p1", snapshot="s1", event="e1", lifecycle="draft")
        self.assertEqual(interface_contract.compatibility(g, dict(g)),
                         {"verdict": "unknown", "basis": "unapproved_clause"})
        approved = dict(g, lifecycle="approved")
        self.assertEqual(interface_contract.compatibility(approved, dict(approved))["verdict"], "compatible")

    def test_clause_links_to_endpoint_in_analysis(self):
        rows = wired_rows()
        rows.append(dict(rec("Clause", "CL-2", clauseKind="assumption", endpointRef="EP-B",
                             predicateRef="PRED-1", eventRef=None, sourceAnchors=["A-1"])))
        self.assertEqual(model_loader.check_interface_contracts(rows), [])
        result = interface_contract.analyze(interface_contract.from_candidate_records(rows))["results"][0]
        contract = next(f for f in result["findings"] if f["check"] == "contract")
        self.assertEqual(contract["reason"], "pending_counterexample_search_doc91")
        self.assertEqual(contract["guarantees"], ["PRED-1"])
        self.assertEqual(contract["assumptions"], ["PRED-1"])

    def test_bidirectional_direction_is_unknown(self):
        rows = wired_rows()
        rows[3]["direction"] = "inout"
        result = interface_contract.analyze(interface_contract.from_candidate_records(rows))["results"][0]
        direction = next(f for f in result["findings"] if f["check"] == "direction")
        self.assertEqual((direction["status"], direction["reason"]),
                         ("unknown", "direction_bidirectional_unspecified"))
        self.assertNotEqual(result["status"], "ok")

    def test_external_refs_resolve_only_when_registry_given(self):
        self.assertEqual(model_loader.check_interface_contracts(bundle()), [])
        text = " ".join(p[1] for p in model_loader.check_interface_contracts(bundle(), external_ids=set()))
        self.assertIn("PAY-1 does not resolve", text)
        self.assertIn("PRED-1 does not resolve", text)
        self.assertEqual(model_loader.check_interface_contracts(
            bundle(), external_ids={"PAY-1", "PRED-1", "PROTO-RV"}), [])

    def test_findings_carry_common_fields(self):
        result = interface_contract.analyze(interface_contract.from_candidate_records(wired_rows()))["results"][0]
        self.assertEqual((result["profile"], result["snapshot"], result["lifecycle"]),
                         ("default", "SNAP-1", "draft"))
        self.assertEqual(result["sourceAnchorRefs"], ["A-1"])
        for finding in result["findings"]:
            self.assertEqual(finding["profile"], "default", finding["check"])
            self.assertEqual(finding["snapshot"], "SNAP-1", finding["check"])

    def test_endpoint_from_other_snapshot_is_unknown(self):
        rows = wired_rows()
        rows[3]["baseSnapshotId"] = "SNAP-2"
        result = interface_contract.analyze(interface_contract.from_candidate_records(rows))["results"][0]
        profile = next(f for f in result["findings"] if f["check"] == "profile")
        self.assertEqual((profile["status"], profile["reason"]), ("unknown", "profile_or_snapshot_differs"))
        self.assertNotEqual(result["status"], "ok")


if __name__ == "__main__":
    unittest.main()
