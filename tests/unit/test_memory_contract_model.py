"""#325 / docs/42 §9.1: Memory, MemoryPort, CollisionRule data types (candidate contract)."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import memory_model as mm

COMMON = dict(snapshotId="SNAP-1", profiles=["p1"], instancePath=["top", "u_ram"], sourceAnchors=["ANC-1"])


def port(pid="P-A", **kw):
    return dict(COMMON, id=pid, kind="MemoryPort", portKind="rw", domainRef="CLK-A", acceptRule="en&we",
                readLatency=1, writeMaskGranularity=8, **kw)


def memory(**kw):
    base = dict(COMMON, id="MEM-1", kind="Memory", depth=256, width=32, bankCount=1, addressMapping="linear",
                initializationPolicy="unspecified", portRefs=["P-A", "P-B"])
    return dict(base, **kw)


def rule(**kw):
    base = dict(COMMON, id="COL-1", kind="CollisionRule", portPair=["P-A", "P-B"], operationPair=["read", "write"],
                addressRelation="same", maskRelation="overlap", timingRelation="same_cycle", readResult="old",
                writeResult="stored", priority=None)
    return dict(base, **kw)


def codes(findings):
    return [(f["code"], f.get("field")) for f in findings]


class Memory(unittest.TestCase):
    def test_invalid_bank_partition_and_profile_shapes(self):
        self.assertIn(('BANK_COUNT_NOT_DIVISOR', 'bankCount'), codes(mm.check_record(memory(bankCount=3))))
        self.assertIn(('PROFILE_MISSING', 'profiles'), codes(mm.check_record(dict(memory(), profiles=[{}]))))

    def test_well_formed_model_has_no_findings(self):
        self.assertEqual(mm.check_model([memory(), port("P-A"), port("P-B"), rule()]), [])

    def test_every_read_result_value_is_accepted_and_others_rejected(self):
        for value in ("old", "new", "no_change", "undefined", "unknown"):
            self.assertEqual(mm.check_record(rule(readResult=value)), [], value)
        for value in ("OLD", "", None, "new_data", 1):
            self.assertEqual(codes(mm.check_record(rule(readResult=value))), [("BAD_READ_RESULT", "readResult")], repr(value))

    def test_missing_fields_are_reported_not_defaulted(self):
        m = memory()
        del m["bankCount"]
        r = rule()
        del r["readResult"]
        self.assertEqual(codes(mm.check_record(m)), [("FIELD_MISSING", "bankCount")])
        self.assertEqual(codes(mm.check_record(r)), [("FIELD_MISSING", "readResult")])

    def test_boundaries(self):
        self.assertIn(("BAD_VALUE", "depth"), codes(mm.check_record(memory(depth=0))))
        self.assertIn(("BAD_VALUE", "width"), codes(mm.check_record(dict(memory(), width="32"))))
        self.assertIn(("BAD_VALUE", "bankCount"), codes(mm.check_record(dict(memory(), bankCount=True))))
        self.assertEqual(mm.check_record(dict(port(), readLatency=0)), [])
        self.assertEqual(mm.check_record(dict(port(), readLatency="unknown", writeMaskGranularity="unknown")), [])
        self.assertIn(("BAD_VALUE", "readLatency"), codes(mm.check_record(dict(port(), readLatency=-1))))
        self.assertIn(("BAD_VALUE", "writeMaskGranularity"), codes(mm.check_record(dict(port(), writeMaskGranularity=0))))
        self.assertIn(("BAD_VALUE", "portPair"), codes(mm.check_record(rule(portPair=["P-A"]))))

    def test_write_write_without_priority_is_flagged_and_no_winner_is_chosen(self):
        found = mm.check_record(rule(operationPair=["write", "write"], readResult="unknown", priority=None))
        self.assertEqual(codes(found), [("PRIORITY_MISSING", "priority")])
        self.assertEqual(mm.check_record(rule(operationPair=["write", "write"], priority="P-A")), [])
        self.assertEqual(mm.check_record(rule(operationPair=["read", "write"], priority=None)), [])

    def test_common_fields_snapshot_profile_instance_anchor(self):
        for field, code in (("snapshotId", "SNAPSHOT_MISSING"), ("profiles", "PROFILE_MISSING"),
                            ("instancePath", "INSTANCE_MISSING")):
            r = memory()
            del r[field]
            self.assertIn((code, field), codes(mm.check_record(r)))
        self.assertIn(("ANCHOR_MISSING", "sourceAnchors"), codes(mm.check_record(memory(sourceAnchors=[]))))
        self.assertIn(("BAD_ANCHORS", "sourceAnchors"), codes(mm.check_record(dict(memory(), sourceAnchors=["bad id"]))))
        self.assertIn(("PROFILE_MISSING", "profiles"), codes(mm.check_record(dict(memory(), profiles=[]))))

    def test_unknown_kind_extra_field_and_non_object(self):
        self.assertEqual([f["code"] for f in mm.check_record("x")], ["NOT_AN_OBJECT"])
        self.assertEqual([f["code"] for f in mm.check_record(dict(memory(), kind="Port"))], ["UNKNOWN_KIND"])
        self.assertIn(("UNEXPECTED_FIELD", "ecc"), codes(mm.check_record(dict(memory(), ecc=True))))

    def test_references_and_scope(self):
        self.assertEqual(codes(mm.check_model([memory(), port("P-A")])), [("DANGLING_REF", "portRefs")])
        other_snap = dict(port("P-B"), snapshotId="SNAP-2")
        self.assertIn(("SNAPSHOT_MISMATCH", "portRefs"), codes(mm.check_model([memory(), port("P-A"), other_snap])))
        other_prof = dict(port("P-B"), profiles=["p2"])
        self.assertIn(("PROFILE_MISMATCH", "portRefs"), codes(mm.check_model([memory(), port("P-A"), other_prof])))
        other_inst = dict(port("P-B"), instancePath=["top", "u_other"])
        self.assertIn(("INSTANCE_MISMATCH", "portRefs"), codes(mm.check_model([memory(), port("P-A"), other_inst])))
        wrong_kind = dict(memory(), id="P-B")
        self.assertIn(("DANGLING_REF", "portPair"), codes(mm.check_model([port("P-A"), wrong_kind, rule()])))
        self.assertEqual([f["code"] for f in mm.check_model([port(), port()])], ["DUPLICATE_ID"])

    def test_candidate_schema_matches_the_module_fields(self):
        schema = json.loads((ROOT / "contracts" / "schemas" / "memory-contract-candidate.schema.json").read_text(encoding="utf-8"))
        for name, kind in (("memory", "Memory"), ("memoryPort", "MemoryPort"), ("collisionRule", "CollisionRule")):
            props = set(schema["$defs"][name]["properties"])
            self.assertEqual(props, set(mm.COMMON) | set(mm.FIELDS[kind]), kind)
            self.assertEqual(set(schema["$defs"][name]["required"]), props)
        self.assertEqual(schema["$defs"]["collisionRule"]["properties"]["readResult"]["enum"], list(mm.READ_RESULTS))


class Loader(unittest.TestCase):
    def load(self, records, snapshot="SNAP-1", profile="p1"):
        import model_loader
        return model_loader.load_memory_candidate(records, snapshot=snapshot, profile=profile)

    def test_well_formed_records_are_accepted(self):
        accepted, problems = self.load([memory(), port("P-A"), port("P-B"), rule()])
        self.assertEqual(problems, [])
        self.assertEqual(len(accepted), 4)

    def test_stale_snapshot_and_profile_are_rejected(self):
        records = [memory(), port("P-A"), port("P-B"), rule()]
        for kw in (dict(snapshot="SNAP-2"), dict(profile="other")):
            accepted, problems = self.load(records, **kw)
            self.assertEqual(accepted, [])
            self.assertEqual({p["code"] for p in problems}, {"stale"})

    def test_invalid_read_result_and_dangling_ref_are_reported(self):
        accepted, problems = self.load([memory(), port("P-A"), rule(readResult="maybe")])
        codes_ = {(p["id"], p["code"]) for p in problems}
        self.assertIn(("COL-1", "BAD_READ_RESULT"), codes_)
        self.assertIn(("MEM-1", "DANGLING_REF"), codes_)
        self.assertEqual([r["id"] for r in accepted], ["P-A"])

    def test_non_list_profiles_is_reported_not_raised(self):
        accepted, problems = self.load([dict(memory(), profiles=5)])
        self.assertEqual(accepted, [])
        self.assertIn(("MEM-1", "PROFILE_MISSING"), {(p["id"], p["code"]) for p in problems})

    def test_non_object_record_is_a_problem(self):
        accepted, problems = self.load(["x"])
        self.assertEqual(accepted, [])
        self.assertEqual(problems[0]["code"], "NOT_AN_OBJECT")


if __name__ == "__main__":
    unittest.main()
