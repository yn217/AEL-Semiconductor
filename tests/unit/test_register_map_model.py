"""#300 / docs/37 §8.1 register map data types (candidate contract)."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import semiconductor_model as sm

SNAP, PROF = "SNAP-1", "default"


def block(**kw):
    base = dict(id="BLK-A", kind="RegisterBlock", snapshotId=SNAP, profileId=PROF, baseBytes=0x1000, addressBits=16,
                busBits=32, endianness="little", alignmentBytes=4, registerRefs=["REG-STATUS"], sourceAnchors=["ANC-1"])
    base.update(kw)
    return base


def reg(**kw):
    base = dict(id="REG-STATUS", kind="Register", snapshotId=SNAP, profileId=PROF, offsetBytes=0x10, widthBits=32,
                count=1, fieldRefs=["FLD-IRQ"], sourceAnchors=["ANC-1"])
    base.update(kw)
    return base


def fld(**kw):
    base = dict(id="FLD-IRQ", kind="Field", snapshotId=SNAP, profileId=PROF, lsb=0, msb=0, resetValue=0,
                resetKnownMask=1, swReadPolicy="RO", swWritePolicy="W1C", hwEffects=[], updateRules=[],
                sourceAnchors=["ANC-1"])
    base.update(kw)
    return base


def codes(records, **kw):
    return [d["code"] for d in sm.validate_register_map(records, SNAP, PROF, **kw)]


class RegisterMapModel(unittest.TestCase):
    def test_register_extent_and_array_alignment(self):
        self.assertIn("ADDRESS_OUT_OF_RANGE", codes([block(addressBits=12), reg(), fld()]))
        self.assertIn("ADDRESS_ALIGNMENT", codes([block(), reg(count=2, strideBytes=5), fld()]))
        self.assertNotIn("ADDRESS_OUT_OF_RANGE", codes([block(baseBytes=0xff0), reg(offsetBytes=12), fld()]))

    def test_malformed_context_alias_path_and_unknown_reset_are_reported(self):
        self.assertIn("BAD_CONTEXT", [d["code"] for d in sm.validate_register_map([block(), reg(), fld()], None, None)])
        self.assertIn("BAD_INSTANCE_PATH", codes([block(instancePath=["top", None]), reg(), fld()]))
        self.assertIn("ALIAS_TARGET_MISSING", codes([block(), reg(aliasRef=[]), fld()]))
        self.assertIn("RESET_OUT_OF_RANGE", codes([block(), reg(), fld(resetValue=-1, resetKnownMask=0)]))
        self.assertEqual(sm.reset_bits(fld(resetValue=None, resetKnownMask=0)), [None])

    def test_valid_records_have_no_diagnostics(self):
        self.assertEqual(codes([block(), reg(), fld()], anchor_ids={"ANC-1"}), [])

    def test_unknown_and_missing_attributes_are_diagnosed(self):
        self.assertIn("UNKNOWN_ATTRIBUTE", codes([block(), reg(), fld(bogus=1)], anchor_ids={"ANC-1"}))
        self.assertIn("UNKNOWN_ATTRIBUTE", codes([block(), reg(instancePath=["top"]), fld()], anchor_ids={"ANC-1"}))
        without_effects = {k: v for k, v in fld().items() if k != "hwEffects"}
        self.assertIn("ATTRIBUTE_MISSING", codes([block(), reg(), without_effects], anchor_ids={"ANC-1"}))

    def test_attribute_types_are_diagnosed_without_crash(self):
        self.assertIn("RESET_MASK_OUT_OF_RANGE", codes([block(), reg(), fld(resetKnownMask="1")], anchor_ids={"ANC-1"}))
        self.assertIn("RESET_OUT_OF_RANGE", codes([block(), reg(), fld(resetKnownMask=0, resetValue="x")], anchor_ids={"ANC-1"}))
        self.assertIn("BAD_REFS", codes([block(), reg(fieldRefs="FLD-IRQ"), fld()], anchor_ids={"ANC-1"}))
        self.assertEqual(sm.reset_bits(fld(resetKnownMask="1")), [None])
        self.assertEqual(sm.reset_bits(fld(resetValue="x", resetKnownMask=1)), [None])

    def test_every_record_needs_a_resolved_anchor(self):
        no_block_anchor = block()
        del no_block_anchor["sourceAnchors"]
        self.assertIn("ANCHOR_MISSING", codes([no_block_anchor, reg(), fld()], anchor_ids={"ANC-1"}))
        self.assertIn("ANCHOR_UNRESOLVED", codes([block(sourceAnchors=["ANC-9"]), reg(), fld()], anchor_ids={"ANC-1"}))
        self.assertIn("ANCHOR_UNRESOLVED", codes([block(), reg(sourceAnchors=["ANC-9"]), fld()], anchor_ids={"ANC-1"}))
        self.assertIn("ANCHOR_UNRESOLVED", codes([block(), reg(), fld(sourceAnchors=["ANC-NOPE"])]))
        self.assertIn("ANCHOR_UNRESOLVED", codes([block(), reg(), fld()]))

    def test_instance_path_must_be_a_segment_list_on_block_only(self):
        self.assertEqual(codes([block(instancePath=["top", "u0"]), reg(), fld()], anchor_ids={"ANC-1"}), [])
        self.assertIn("BAD_INSTANCE_PATH", codes([block(instancePath="junk"), reg(), fld()], anchor_ids={"ANC-1"}))
        self.assertIn("BAD_INSTANCE_PATH", codes([block(instancePath=[]), reg(), fld()], anchor_ids={"ANC-1"}))

    def test_schema_matches_spec_property_sets(self):
        defs = json.loads((ROOT / "contracts" / "schemas" / "register-map-candidate.schema.json").read_text())["$defs"]
        want = {"registerBlock": "baseBytes addressBits busBits endianness alignmentBytes registerRefs",
                "register": "offsetBytes widthBits count strideBytes aliasRef resetDomainRef fieldRefs",
                "field": "lsb msb resetValue resetKnownMask swReadPolicy swWritePolicy hwEffects updateRules sourceAnchors"}
        for name, props in want.items():
            self.assertLessEqual(set(props.split()), set(defs[name]["properties"]))

    def test_reset_known_mask_zero_bits_are_unknown_not_zero(self):
        f = fld(lsb=0, msb=3, resetValue=0b1010, resetKnownMask=0b0110)
        self.assertEqual(sm.reset_bits(f), [None, 1, 0, None])
        self.assertEqual(sm.reset_bits(fld(resetValue=0, resetKnownMask=0)), [None])
        self.assertEqual(sm.reset_bits(fld(resetValue=None, resetKnownMask=0)), [None])

    def test_reset_mask_missing_or_out_of_range(self):
        missing = fld()
        del missing["resetKnownMask"]
        self.assertIn("RESET_MASK_MISSING", codes([block(), reg(), missing]))
        self.assertEqual(sm.reset_bits(missing), [None])
        self.assertIn("RESET_MASK_OUT_OF_RANGE", codes([block(), reg(), fld(resetKnownMask=2)]))
        self.assertIn("RESET_OUT_OF_RANGE", codes([block(), reg(), fld(resetValue=2)]))

    def test_snapshot_and_profile_mixing_rejected(self):
        self.assertIn("SNAPSHOT_PROFILE_MISMATCH", codes([block(), reg(snapshotId="SNAP-0"), fld()]))
        self.assertIn("SNAPSHOT_PROFILE_MISMATCH", codes([block(), reg(), fld(profileId="other")]))

    def test_ids_and_references(self):
        self.assertIn("DUPLICATE_ID", codes([block(), reg(), reg(), fld()]))
        self.assertIn("BAD_ID", codes([block(), reg(), fld(), dict(kind="Field")]))
        self.assertIn("REF_MISSING", codes([block(), reg(fieldRefs=["FLD-NONE"]), fld()]))
        self.assertIn("REF_MISSING", codes([block(registerRefs=["FLD-IRQ"]), reg(), fld()]))
        self.assertIn("FIELD_ORPHAN", codes([block(), reg(fieldRefs=[]), fld()]))
        self.assertIn("UNKNOWN_KIND", codes([dict(id="X-1", kind="Region")]))

    def test_anchors(self):
        self.assertIn("ANCHOR_MISSING", codes([block(), reg(), fld(sourceAnchors=[])]))
        self.assertIn("ANCHOR_UNRESOLVED", codes([block(), reg(), fld()], anchor_ids={"ANC-2"}))

    def test_field_bounds_and_overlap(self):
        self.assertIn("BAD_RANGE", codes([block(), reg(), fld(lsb=3, msb=1)]))
        self.assertIn("OUT_OF_RANGE", codes([block(), reg(widthBits=8), fld(lsb=4, msb=8)]))
        self.assertEqual(codes([block(), reg(widthBits=8), fld(lsb=4, msb=7)], anchor_ids={"ANC-1"}), [])
        two = [block(), reg(fieldRefs=["FLD-IRQ", "FLD-B"]), fld(lsb=0, msb=3), fld(id="FLD-B", lsb=3, msb=4)]
        self.assertIn("OVERLAP", codes(two))
        two[3]["lsb"] = 4
        self.assertEqual(codes(two, anchor_ids={"ANC-1"}), [])

    def test_block_and_register_bounds(self):
        self.assertIn("BAD_BUS_BITS", codes([block(busBits=12), reg(), fld()]))
        self.assertIn("BAD_ALIGNMENT", codes([block(alignmentBytes=0), reg(), fld()]))
        self.assertIn("BAD_ENDIANNESS", codes([block(endianness="mixed"), reg(), fld()]))
        self.assertIn("BAD_WIDTH", codes([block(), reg(widthBits=0), fld()]))
        self.assertIn("BAD_STRIDE", codes([block(), reg(count=4), fld()]))
        self.assertIn("BAD_STRIDE", codes([block(), reg(count=4, strideBytes=2), fld()]))
        self.assertEqual(codes([block(), reg(count=4, strideBytes=4), fld()], anchor_ids={"ANC-1"}), [])
        self.assertIn("BAD_COUNT", codes([block(), reg(count=0), fld()]))
        self.assertIn("BAD_BASE", codes([block(baseBytes=True), reg(), fld()]))

    def test_alias_and_unknown_policy(self):
        self.assertIn("ALIAS_TARGET_MISSING", codes([block(), reg(aliasRef="REG-NONE"), fld()]))
        self.assertIn("ALIAS_TARGET_MISSING", codes([block(), reg(aliasRef="REG-STATUS"), fld()]))
        self.assertIn("UNKNOWN_POLICY", codes([block(), reg(), fld(swWritePolicy="W0C")]))
        self.assertEqual(codes([block(), reg(), fld(swWritePolicy="unknown")], anchor_ids={"ANC-1"}), [])

    def test_element_address_is_arbitrary_precision_and_bounded(self):
        b, r = block(baseBytes=1 << 70), reg(count=4, strideBytes=0x20)
        self.assertEqual(sm.element_address(b, r, 3), (1 << 70) + 0x10 + 3 * 0x20)
        self.assertEqual(sm.element_address(b, reg(), 0), (1 << 70) + 0x10)
        for bad in (-1, 4, True):
            with self.assertRaises(ValueError):
                sm.element_address(b, r, bad)

    def test_register_without_count_is_diagnosed_and_has_no_address(self):
        no_count = reg()
        del no_count["count"]
        self.assertIn("ATTRIBUTE_MISSING", codes([block(), no_count, fld()], anchor_ids={"ANC-1"}))
        self.assertIn("BAD_COUNT", codes([block(), no_count, fld()], anchor_ids={"ANC-1"}))
        with self.assertRaises(ValueError):
            sm.element_address(block(), no_count, 0)

    def test_array_register_without_stride_has_no_address(self):
        b, unknown_stride = block(), reg(count=4)
        for index in (0, 3):
            with self.assertRaises(ValueError):
                sm.element_address(b, unknown_stride, index)

    def test_single_register_ignores_stride_type_in_address(self):
        self.assertEqual(sm.element_address(block(), reg(strideBytes="x"), 0), 0x1000 + 0x10)

    def test_stride_type_is_diagnosed_even_for_single_register(self):
        for bad in (0, "x", True):
            self.assertIn("BAD_STRIDE", codes([block(), reg(strideBytes=bad), fld()], anchor_ids={"ANC-1"}))
        self.assertEqual(codes([block(), reg(strideBytes=4), fld()], anchor_ids={"ANC-1"}), [])

    def test_reset_bits_out_of_field_width_are_all_unknown(self):
        self.assertEqual(sm.reset_bits(fld(resetValue=2, resetKnownMask=1)), [None])
        self.assertEqual(sm.reset_bits(fld(resetValue=1, resetKnownMask=3)), [None])
        self.assertEqual(sm.reset_bits(fld(lsb=0, msb=3, resetValue=0b1010, resetKnownMask=0b10000)), [None] * 4)
        self.assertEqual(sm.reset_bits(fld(lsb=0, msb=3, resetValue=0b1010, resetKnownMask=0b1111)), [0, 1, 0, 1])

    def test_instance_paths_must_be_distinct_per_block(self):
        second = block(id="BLK-B", registerRefs=[], instancePath=["top", "u0"])
        self.assertIn("INSTANCE_DUPLICATE", codes([block(instancePath=["top", "u0"]), second, reg(), fld()], anchor_ids={"ANC-1"}))
        second["instancePath"] = ["top", "u1"]
        self.assertEqual(codes([block(instancePath=["top", "u0"]), second, reg(), fld()], anchor_ids={"ANC-1"}), [])

    def test_schema_requires_anchor_on_block_and_register(self):
        defs = json.loads((ROOT / "contracts" / "schemas" / "register-map-candidate.schema.json").read_text())["$defs"]
        self.assertIn("sourceAnchors", defs["registerBlock"]["required"])
        self.assertIn("sourceAnchors", defs["register"]["required"])


class RegisterMapLoader(unittest.TestCase):
    def load(self, records, **kw):
        import model_loader
        return model_loader.load_register_map_candidate(records, SNAP, PROF, **kw)

    def test_valid_records_load(self):
        result = self.load([block(), reg(), fld()], known_anchor_ids={"ANC-1"})
        self.assertEqual(result, {"ok": True, "diagnostics": [], "unknownResetFields": []})

    def test_unknown_reset_bits_are_reported_not_filled(self):
        result = self.load([block(), reg(), fld(lsb=0, msb=0, resetValue=0, resetKnownMask=0)], known_anchor_ids={"ANC-1"})
        self.assertTrue(result["ok"])
        self.assertEqual(result["unknownResetFields"], ["FLD-IRQ"])

    def test_reset_value_out_of_width_is_not_ok_and_unknown(self):
        result = self.load([block(), reg(), fld(resetValue=2, resetKnownMask=1)], known_anchor_ids={"ANC-1"})
        self.assertFalse(result["ok"])
        self.assertEqual(result["unknownResetFields"], ["FLD-IRQ"])

    def test_string_reset_mask_is_reported_without_crash(self):
        result = self.load([block(), reg(), fld(resetKnownMask="1")], known_anchor_ids={"ANC-1"})
        self.assertFalse(result["ok"])
        self.assertEqual(result["unknownResetFields"], ["FLD-IRQ"])

    def test_unresolved_anchor_without_anchor_index_is_not_ok(self):
        self.assertFalse(self.load([block(), reg(), fld(sourceAnchors=["ANC-NOPE"])])["ok"])

    def test_invalid_records_are_rejected(self):
        self.assertFalse(self.load([block(), reg(snapshotId="SNAP-0"), fld()])["ok"])
        self.assertFalse(self.load([block(), reg(), fld(profileId="other")])["ok"])
        self.assertFalse(self.load([block(), reg(), fld(sourceAnchors=["ANC-9"])], known_anchor_ids={"ANC-1"})["ok"])
        self.assertFalse(self.load([block(), reg(), fld(), "junk"])["ok"])

    def test_malformed_field_range_does_not_crash(self):
        result = self.load([block(), reg(), fld(lsb=3, msb=1)])
        self.assertIn("BAD_RANGE", [d["code"] for d in result["diagnostics"]])
        self.assertEqual(result["unknownResetFields"], [])

    def test_id_pattern_matches_record_schema_common_id(self):
        schema = (ROOT / "contracts" / "schemas" / "record.schema.json").read_text(encoding="utf8")
        self.assertIn('"pattern": "^[A-Z][A-Z0-9_-]*$"', schema)
        for bad in ("blk-a", "1BLK", "BLK A", ""):
            self.assertIn("BAD_ID", codes([block(id=bad)]))


if __name__ == "__main__":
    unittest.main()
