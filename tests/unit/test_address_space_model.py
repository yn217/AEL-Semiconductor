"""#365 / docs/50 9.1: address-space data types (candidate schema + loader). ADDR-D01..D05 data shape only."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import model_loader

SNAP, PROF = "SNAP-1", "default"


def common(rid, kind):
    return dict(schemaVersion=1, id=rid, title=rid, revision=1, lifecycle="draft", owner="yn217",
                profileId=PROF, baseSnapshotId=SNAP, sourceAnchorRefs=["ANC-ADDR"], instancePath=["top"], kind=kind)


def region(rid, base, size, **kw):
    r = dict(common(rid, "Region"), base=base, size=size, targetRef="TGT-A", permissions=["read"],
             decodeCondition={"state": "unknown"}, priority={"state": "unknown"}, aliasRef=None, translationRef=None)
    r.update(kw)
    return r


def space(refs, bits=16, unit="byte"):
    return dict(common("SPACE-A", "AddressSpace"), addressBits=bits, unit=unit, regionRefs=refs)


def translation(**kw):
    t = dict(common("TR-1", "Translation"), translationKind="remap", sourceSpaceRef="SPACE-A",
             targetSpaceRef="SPACE-A", offset="4096", mappingRef=None)
    t.update(kw)
    return t


def access(**kw):
    a = dict(common("ACC-1", "Access"), address="4351", lengthBytes="2", operation="read",
             privilege={"state": "unknown"}, securityContext={"state": "notApplicable"}, burstKind="single")
    a.update(kw)
    return a


def load(records, snap=SNAP, prof=PROF):
    return model_loader.load_address_space_candidates(records, snap, prof)


def codes(result):
    return [f["code"] for f in result["findings"]]


class AddressSpaceModel(unittest.TestCase):
    def test_large_declared_width_does_not_allocate_address_space(self):
        out = load([space(['REG-1'], bits=10**9), region('REG-1', '0', '1')])
        self.assertEqual(out['findings'], [])

    def test_all_four_types_load(self):
        r1, r2 = region("REG-1", "4096", "256"), region("REG-2", "4352", "256")
        out = load([space(["REG-1", "REG-2"]), r1, r2, translation(), access()])
        self.assertEqual(out["findings"], [])
        self.assertEqual(set(out["records"]), {"SPACE-A", "REG-1", "REG-2", "TR-1", "ACC-1"})

    def test_d01_adjacent_regions_are_both_accepted_without_overlap_verdict(self):
        out = load([space(["REG-1", "REG-2"]), region("REG-1", "4096", "256"), region("REG-2", "4352", "256")])
        self.assertEqual(out["findings"], [])
        self.assertNotIn("overlap", codes(out))

    def test_unknown_is_not_zero_or_default(self):
        r = region("REG-1", "0", "16")
        self.assertEqual(load([space(["REG-1"]), r])["records"]["REG-1"]["priority"], {"state": "unknown"})
        bad = region("REG-1", "0", "16", priority=None)
        self.assertEqual(codes(load([bad])), ["schema"])
        self.assertEqual(codes(load([region("REG-1", "0", "16", priority=0)])), [])

    def test_d05_upper_bound_uses_arbitrary_precision(self):
        self.assertEqual(codes(load([space(["REG-1"]), region("REG-1", "65280", "256")])), [])
        self.assertEqual(codes(load([space(["REG-1"]), region("REG-1", "65280", "257")])), ["out-of-range"])
        big = str(2 ** 70)
        self.assertEqual(codes(load([space(["REG-1"], bits=64), region("REG-1", big, "1")])), ["out-of-range"])
        self.assertEqual(codes(load([space(["REG-1"], bits=72), region("REG-1", big, "1")])), [])

    def test_word_unit_bounds_are_unknown(self):
        out = load([space(["REG-1"], unit="word"), region("REG-1", "0", "1")])
        self.assertEqual(codes(out), ["bounds-unknown"])

    def test_size_zero_negative_and_non_decimal_rejected(self):
        for kw in ({"size": "0"}, {"size": "-1"}, {"base": "-1"}, {"base": "0x10"}, {"size": 16}):
            self.assertEqual(codes(load([region("REG-1", **{"base": "0", "size": "16", **kw})])), ["schema"], kw)
        self.assertEqual(codes(load([access(lengthBytes="0")])), ["schema"])

    def test_missing_and_extra_fields_rejected(self):
        r = region("REG-1", "0", "16")
        del r["targetRef"]
        self.assertEqual(codes(load([r])), ["schema"])
        r = region("REG-1", "0", "16")
        r["extra"] = 1
        self.assertEqual(codes(load([r])), ["schema"])
        a = access()
        del a["sourceAnchorRefs"]
        self.assertEqual(codes(load([a])), ["schema"])
        self.assertEqual(codes(load(["x"])), ["schema"])

    def test_snapshot_and_profile_mismatch_excluded(self):
        recs = [region("REG-1", "0", "16")]
        self.assertEqual(codes(load(recs, snap="SNAP-2")), ["stale-snapshot"])
        self.assertEqual(load(recs, snap="SNAP-2")["records"], {})
        self.assertEqual(codes(load(recs, prof="other")), ["profile-mismatch"])

    def test_unresolved_references(self):
        self.assertEqual(codes(load([space(["REG-9"])])), ["unresolved-ref"])
        self.assertEqual(codes(load([region("REG-1", "0", "16", aliasRef="REG-9")])), ["unresolved-ref"])
        self.assertEqual(codes(load([region("REG-1", "0", "16", translationRef="TR-1")])), ["unresolved-ref"])
        self.assertEqual(codes(load([translation()])), ["unresolved-ref", "unresolved-ref"])
        self.assertEqual(codes(load([region("REG-1", "0", "16", aliasRef="REG-1", translationRef="TR-1"),
                                     space(["REG-1"]), translation()])), [])

    def test_stale_referent_is_unresolved(self):
        stale = region("REG-1", "0", "16", baseSnapshotId="SNAP-0")
        self.assertEqual(codes(load([space(["REG-1"]), stale])), ["stale-snapshot", "unresolved-ref"])

    def test_duplicate_id_cannot_resolve_references(self):
        first, second = region("REG-1", "0", "16"), region("REG-1", "32", "16")
        out = load([space(["REG-1"]), first, second])
        self.assertEqual(codes(out), ["duplicate-id", "unresolved-ref"])
        self.assertNotIn("REG-1", out["records"])

    def test_access_crossing_boundary_is_representable(self):
        out = load([access(address="4351", lengthBytes="2")])
        self.assertEqual(out["findings"], [])
        a = copy.deepcopy(access())
        a["operation"] = ""
        self.assertEqual(codes(load([a])), ["schema"])


ROOT = Path(__file__).resolve().parents[2]
COMMON = ["schemaVersion", "id", "title", "revision", "lifecycle", "owner", "profileId",
          "baseSnapshotId", "sourceAnchorRefs", "instancePath"]
SPEC_FIELDS = {
    "AddressSpace": ["addressBits", "unit", "regionRefs"],
    "Region": ["base", "size", "targetRef", "permissions", "decodeCondition", "priority", "aliasRef", "translationRef"],
    "Translation": ["translationKind", "sourceSpaceRef", "targetSpaceRef", "offset", "mappingRef"],
    "Access": ["address", "lengthBytes", "operation", "privilege", "securityContext", "burstKind"],
}


class ContractReconciliation(unittest.TestCase):
    """Field-by-field check against contracts/schemas/record.schema.json (docs/19) and docs/89 8.2."""

    @classmethod
    def setUpClass(cls):
        import json
        cls.cand = json.loads((ROOT / "contracts/schemas/address-space-candidate.schema.json").read_text("utf8"))
        cls.rec = json.loads((ROOT / "contracts/schemas/record.schema.json").read_text("utf8"))

    def resolve(self, schema, node):
        if isinstance(node, list):
            return [self.resolve(schema, n) for n in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            return self.resolve(schema, schema["$defs"][node["$ref"].rsplit("/", 1)[1]])
        return {k: self.resolve(schema, v) for k, v in node.items()}

    def test_common_fields_match_record_schema(self):
        base = self.rec["$defs"]["decisionTable"]["properties"]
        for kind in SPEC_FIELDS:
            props = self.cand["$defs"][kind]["properties"]
            for name in COMMON:
                self.assertEqual(self.resolve(self.cand, props[name]), self.resolve(self.rec, base[name]), (kind, name))

    def test_typed_fields_are_exactly_the_spec_list_with_translation_rename(self):
        for kind, fields in SPEC_FIELDS.items():
            props = self.cand["$defs"][kind]["properties"]
            self.assertEqual(set(props) - set(COMMON) - {"kind"}, set(fields), kind)
            self.assertEqual(set(self.cand["$defs"][kind]["required"]), set(props), kind)

    def test_translation_kind_is_renamed_pending_contract_review(self):
        t = translation()
        self.assertEqual(load([t, space([])])["records"]["TR-1"]["translationKind"], "remap")
        spec_named = {k: v for k, v in t.items() if k != "translationKind"}
        spec_named["kind"] = "remap"
        self.assertEqual(codes(load([spec_named])), ["schema"])

    def test_docs_89_snapshot_id_corresponds_to_base_snapshot_id(self):
        doc = (ROOT / "docs/89-semiconductor-ir.md").read_text("utf8")
        self.assertIn("snapshotId/profileId", doc)
        self.assertIn("baseSnapshotId", self.cand["$defs"]["Region"]["properties"])
        self.assertNotIn("snapshotId", self.cand["$defs"]["Region"]["properties"])

    def test_source_anchor_refs_follow_record_schema_cardinality(self):
        a = access(sourceAnchorRefs=[])
        self.assertEqual(codes(load([a])), [])
        self.assertEqual(codes(load([access(sourceAnchorRefs=["ANC-A", "ANC-A"])])), ["schema"])
        self.assertEqual(codes(load([access(sourceAnchorRefs=["bad id"])])), ["schema"])


if __name__ == "__main__":
    unittest.main()
