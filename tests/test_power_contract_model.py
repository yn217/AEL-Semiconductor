"""#350 / docs/47 §9.1: power contract data types (candidate schema + checks). Temporary fixtures, not product output."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import power_contract as pc

COMMON = dict(schemaVersion=1, snapshotId="SNAP1", profileId="PROF1", instanceScope=["top.u_core"],
              anchorRefs=["ANC-PWR-1"], lifecycle="draft")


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
        self.assertEqual(pc.check_bundle(bundle(), "SNAP1", "PROF1"), [])

    def test_unknown_and_not_applicable_are_kept_distinct_from_values(self):
        off = bundle()[2]
        self.assertEqual(pc.unknown_facts(off), [("clockPolicy", "unknown"), ("resetPolicy", "not_applicable")])
        self.assertEqual(pc.unknown_facts(bundle()[3]), [("guards[0]", "unknown"), ("timeoutPolicy", "unknown")])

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
        for key in ("snapshotId", "profileId", "instanceScope", "anchorRefs", "id"):
            rec = bundle()[0]
            del rec[key]
            self.assertTrue(pc.validate_record(rec), key)
        rec = bundle()[0]
        rec["anchorRefs"] = []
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
        found = pc.check_bundle(records, "SNAP1", "PROF1")
        self.assertEqual(sorted(codes(found)), ["DANGLING_REF", "DANGLING_STEP", "DUPLICATE_ID", "KIND_MISMATCH"])

    def test_transition_must_reference_power_states(self):
        records = bundle()
        records[3]["to"] = "RET-CTX"
        self.assertEqual(codes(pc.check_bundle(records, "SNAP1", "PROF1")), ["KIND_MISMATCH"])


if __name__ == "__main__":
    unittest.main()
