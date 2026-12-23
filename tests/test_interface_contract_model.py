import copy
import unittest

import model_loader

HEAD = dict(schemaVersion=1, revision=1, lifecycle="draft", profileId="default",
            baseSnapshotId="SNAP-1")


def rec(kind, rid, **kw):
    out = dict(HEAD, kind=kind, id=rid)
    if kind != "Clause":
        out["sourceAnchorRefs"] = ["A-1"]
    out.update(kw)
    return out


def endpoint(rid, inst, direction="output", **kw):
    return rec("Endpoint", rid, instanceRef=inst, portRef="P-DATA", direction=direction,
               typeRef=None, domainRefs=[], role=None, **kw)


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
        rec("Clause", "CL-1", clauseKind="guarantee", predicateRef="PRED-1", eventRef=None,
            sourceAnchors=["A-1"]),
    ]


class InterfaceContractModelTest(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
