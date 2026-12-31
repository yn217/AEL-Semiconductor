"""#350 / docs/47 §9.1: power contract data types (candidate schema + checks). Temporary fixtures, not product output."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import power_contract as pc

COMMON = dict(schemaVersion=1, snapshotId="SNAP1", profileId="PROF1", instancePath=["top", "u_core"],
              sourceAnchorRefs=["ANC-PWR-1"], lifecycle="draft", layer="spec_intent")
ANCHORS = {"ANC-PWR-1"}
INSTANCES = {"U_CORE"}


def fact(value=None, status="specified"):
    return dict(status=status, value=value) if status == "specified" else dict(status=status)


def bundle():
    return [
        dict(COMMON, id="PD-CORE", kind="PowerDomain", instanceRefs=["U_CORE"], supplyRefs=["VDD-CORE"],
             stateRefs=["PS-ON", "PS-OFF"], retentionRefs=["RET-CTX"], isolationRefs=["ISO-OUT"]),
        dict(COMMON, id="PS-ON", kind="PowerState", supplyStatus=fact("on"), clockPolicy=fact("running"),
             resetPolicy=fact("deasserted"), allowedOperationRefs=["OP-WRITE"]),
        dict(COMMON, id="PS-OFF", kind="PowerState", supplyStatus=fact("off"), clockPolicy=fact(status="unknown"),
             resetPolicy=fact(status="not_applicable"), allowedOperationRefs=[]),
        dict(COMMON, id="PT-DOWN", kind="PowerTransition", **{"from": "PS-ON", "to": "PS-OFF"},
             steps=[dict(stepId="ST-ISO", action=fact("isolate"), after=[]),
                    dict(stepId="ST-OFF", action=fact("power off"), after=["ST-ISO"])],
             guards=[fact(status="unknown")], timeoutPolicy=fact(status="unknown")),
        dict(COMMON, id="ISO-OUT", kind="Isolation", boundaryRef="BND-OUT", clampValue=fact("0"),
             enableCondition=fact("iso_en"), ),
        dict(COMMON, id="RET-CTX", kind="Retention", targetRef="REG-CTX", saveEvent=fact("save_req"),
             restoreEvent=fact(status="unknown"), validityRule=fact(status="unknown")),
    ]


def codes(findings):
    return [f["code"] for f in findings]


class PowerContract(unittest.TestCase):
    def test_valid_bundle_has_no_findings_apart_from_dangling_external_refs(self):
        # BND-OUT / REG-CTX are external boundary/target IDs, so only PD-CORE-local kinds are cross-checked.
        self.assertEqual(pc.check_bundle(bundle(), "SNAP1", "PROF1", ANCHORS, INSTANCES), [])

    def test_anchor_and_instance_refs_must_resolve_against_catalogs(self):
        rec = bundle()
        rec[0]["instanceRefs"] = ["U_CORE"]
        self.assertEqual(pc.check_bundle(rec, "SNAP1", "PROF1", ANCHORS, INSTANCES), [])
        rec[0]["instanceRefs"] = ["NO-SUCH"]
        rec[1]["sourceAnchorRefs"] = ["NO-ANCHOR"]
        found = pc.check_bundle(rec, "SNAP1", "PROF1", ANCHORS, INSTANCES)
        self.assertEqual(sorted(codes(found)), ["UNRESOLVED_ANCHOR", "UNRESOLVED_INSTANCE"])
        self.assertEqual(codes(pc.check_bundle(bundle(), "SNAP1", "PROF1")).count("UNRESOLVED_ANCHOR"), 6)

    def test_unknown_and_not_applicable_are_kept_distinct_from_values(self):
        off = bundle()[2]
        self.assertEqual(pc.unknown_facts(off), [("clockPolicy", "unknown"), ("resetPolicy", "not_applicable")])
        self.assertEqual(pc.unknown_facts(bundle()[3]), [("guards[0]", "unknown"), ("timeoutPolicy", "unknown")])

    def test_unknown_step_action_is_listed(self):
        rec = bundle()[3]
        rec["steps"][1]["action"] = fact(status="unknown")
        self.assertIn(("steps[1].action", "unknown"), pc.unknown_facts(rec))

    def test_unknown_step_dependencies_are_not_an_empty_order(self):
        rec = bundle()[3]
        rec["steps"][1]["after"] = dict(status="unknown")
        self.assertEqual(pc.validate_record(rec), [])
        self.assertIn(("steps[1].after", "unknown"), pc.unknown_facts(rec))

    def test_undefined_ref_array_is_distinct_from_empty_array(self):
        rec = bundle()[0]
        rec["isolationRefs"] = dict(status="unknown")
        self.assertEqual(pc.validate_record(rec), [])
        self.assertIn(("isolationRefs", "unknown"), pc.unknown_facts(rec))
        self.assertEqual(pc.check_bundle(bundle(), "SNAP1", "PROF1", ANCHORS, INSTANCES), [])
        rec["isolationRefs"] = dict(status="specified")
        self.assertTrue(pc.validate_record(rec))

    def test_layer_is_required_and_closed(self):
        rec = bundle()[0]
        del rec["layer"]
        self.assertTrue(pc.validate_record(rec))
        rec = bundle()[0]
        rec["layer"] = "rtl_extraction+spec"
        self.assertTrue(pc.validate_record(rec))

    def test_duplicate_and_cyclic_steps_are_reported(self):
        records = bundle()
        records[3]["steps"].append(dict(stepId="ST-ISO", action=fact("again"), after=[]))
        records[3]["steps"][0]["after"] = ["ST-OFF"]
        found = pc.check_bundle(records, "SNAP1", "PROF1", ANCHORS, INSTANCES)
        self.assertEqual(sorted(codes(found)), ["DUPLICATE_STEP", "STEP_CYCLE"])
        records = bundle()
        records[3]["steps"][0]["after"] = ["ST-ISO"]
        self.assertEqual(codes(pc.check_bundle(records, "SNAP1", "PROF1", ANCHORS, INSTANCES)), ["STEP_CYCLE"])

    def test_fact_value_rules(self):
        rec = bundle()[4]
        rec["clampValue"] = dict(status="unknown", value="0")
        self.assertTrue(pc.validate_record(rec))
        rec["clampValue"] = dict(status="specified")
        self.assertTrue(pc.validate_record(rec))
        rec["clampValue"] = fact("0")          # "0" is a value, distinct from unknown
        self.assertEqual(pc.validate_record(rec), [])

    def test_missing_required_field_and_unknown_field_rejected(self):
        rec = bundle()[4]
        del rec["enableCondition"]
        self.assertTrue(pc.validate_record(rec))
        rec = bundle()[5]
        rec["inferredDefault"] = 1
        self.assertTrue(pc.validate_record(rec))

    def test_common_fields_required(self):
        for key in ("snapshotId", "profileId", "instancePath", "sourceAnchorRefs", "id"):
            rec = bundle()[0]
            del rec[key]
            self.assertTrue(pc.validate_record(rec), key)
        rec = bundle()[0]
        rec["sourceAnchorRefs"] = []
        self.assertTrue(pc.validate_record(rec))

    def test_common_types_match_record_schema(self):
        import json
        rec_schema = json.loads((Path(__file__).resolve().parents[2] / "contracts" / "schemas" / "record.schema.json").read_text(encoding="utf-8"))
        cand = json.loads(pc.SCHEMA_PATH.read_text(encoding="utf-8"))["$defs"]
        self.assertEqual(cand["id"]["pattern"], rec_schema["$defs"]["id"]["pattern"])
        self.assertEqual(cand["common"]["properties"]["profileId"]["pattern"], rec_schema["$defs"]["profile"]["pattern"])
        # instance path: same shape as record.schema.json instancePath (non-empty string segments, >= 1)
        path = next(v["properties"]["instancePath"] for k, v in rec_schema["$defs"].items()
                    if isinstance(v, dict) and "instancePath" in v.get("properties", {}))
        scope = cand["common"]["properties"]["instancePath"]
        self.assertEqual({k: scope[k] for k in ("type", "items", "minItems")},
                         {k: path[k] for k in ("type", "items", "minItems")})

    def test_profile_id_follows_record_profile_pattern(self):
        for bad in ("PROF:1", "", "PROF 1"):
            rec = bundle()[0]
            rec["profileId"] = bad
            self.assertTrue(pc.validate_record(rec), bad)
        for ok in ("PROF.1-a_b", "prof1"):
            rec = bundle()[0]
            rec["profileId"] = ok
            self.assertEqual(pc.validate_record(rec), [], ok)

    def test_instance_path_is_a_path_and_instance_refs_are_ids(self):
        rec = bundle()[0]
        rec["instancePath"] = ["top", "u_core", "top"]      # repeated segments are legal in a path
        self.assertEqual(pc.validate_record(rec), [])
        for bad in ([], [""], "top.u_core"):
            rec = bundle()[0]
            rec["instancePath"] = bad
            self.assertTrue(pc.validate_record(rec), repr(bad))
        rec = bundle()[0]
        rec["instanceRefs"] = ["top.u_core"]                 # a path is not a definition/instance ID
        self.assertTrue(pc.validate_record(rec))

    def test_unknown_kind_rejected(self):
        rec = bundle()[0]
        rec["kind"] = "PowerIsland"
        self.assertTrue(pc.validate_record(rec))

    def test_snapshot_and_profile_mismatch(self):
        found = pc.check_bundle(bundle(), "SNAP2", "PROF2")
        self.assertEqual(codes(found).count("SNAPSHOT_MISMATCH"), 6)
        self.assertEqual(codes(found).count("PROFILE_MISMATCH"), 6)

    def test_dangling_wrong_kind_and_duplicate(self):
        records = bundle()
        records[0]["stateRefs"] = ["PS-ON", "PS-MISSING", "ISO-OUT"]
        records[3]["steps"][1]["after"] = ["ST-NOPE"]
        records.append(copy.deepcopy(records[1]))
        found = pc.check_bundle(records, "SNAP1", "PROF1", ANCHORS, INSTANCES)
        self.assertEqual(sorted(codes(found)), ["DANGLING_REF"] * 3 + ["DANGLING_STEP", "DUPLICATE_ID", "KIND_MISMATCH"])
        refs = sorted(f["ref"] for f in found if f["code"] == "DANGLING_REF")
        self.assertEqual(refs, ["PS-MISSING", "PS-ON", "PS-ON"])

    def test_transition_must_reference_power_states(self):
        records = bundle()
        records[3]["to"] = "RET-CTX"
        self.assertEqual(codes(pc.check_bundle(records, "SNAP1", "PROF1", ANCHORS, INSTANCES)), ["KIND_MISMATCH"])

    def test_product_loader_returns_the_same_findings(self):
        import model_loader
        self.assertEqual(model_loader.load_power_contract(bundle(), snapshot_id="SNAP1", profile_id="PROF1",
                                                          anchor_ids=ANCHORS, instance_ids=INSTANCES), [])
        found = model_loader.load_power_contract(bundle(), snapshot_id="SNAP2", profile_id="PROF1",
                                                 anchor_ids=ANCHORS, instance_ids=INSTANCES)
        self.assertEqual(codes(found).count("SNAPSHOT_MISMATCH"), 6)


if __name__ == "__main__":
    unittest.main()
