"""#300 / docs/37 §8.1 register map data types (candidate contract)."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import semiconductor_model as sm

SNAP, PROF = "SNAP-1", "default"


def block(**kw):
    base = dict(id="BLK-A", kind="RegisterBlock", snapshotId=SNAP, profileId=PROF, baseBytes=0x1000, addressBits=16,
                busBits=32, endianness="little", alignmentBytes=4, registerRefs=["REG-STATUS"])
    base.update(kw)
    return base


def reg(**kw):
    base = dict(id="REG-STATUS", kind="Register", snapshotId=SNAP, profileId=PROF, offsetBytes=0x10, widthBits=32,
                fieldRefs=["FLD-IRQ"])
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
    def test_malformed_context_alias_path_and_unknown_reset_are_reported(self):
        self.assertIn("BAD_CONTEXT", [d["code"] for d in sm.validate_register_map([block(), reg(), fld()], None, None)])
        self.assertIn("BAD_INSTANCE_PATH", codes([block(instancePath=["top", None]), reg(), fld()]))
        self.assertIn("ALIAS_TARGET_MISSING", codes([block(), reg(aliasRef=[]), fld()]))
        self.assertIn("RESET_OUT_OF_RANGE", codes([block(), reg(), fld(resetValue=-1, resetKnownMask=0)]))
        self.assertEqual(sm.reset_bits(fld(resetValue=None, resetKnownMask=0)), [None])

    def test_valid_records_have_no_diagnostics(self):
        self.assertEqual(codes([block(), reg(), fld()], anchor_ids={"ANC-1"}), [])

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
        self.assertEqual(codes([block(), reg(widthBits=8), fld(lsb=4, msb=7)]), [])
        two = [block(), reg(fieldRefs=["FLD-IRQ", "FLD-B"]), fld(lsb=0, msb=3), fld(id="FLD-B", lsb=3, msb=4)]
        self.assertIn("OVERLAP", codes(two))
        two[3]["lsb"] = 4
        self.assertEqual(codes(two), [])

    def test_block_and_register_bounds(self):
        self.assertIn("BAD_BUS_BITS", codes([block(busBits=12), reg(), fld()]))
        self.assertIn("BAD_ALIGNMENT", codes([block(alignmentBytes=0), reg(), fld()]))
        self.assertIn("BAD_ENDIANNESS", codes([block(endianness="mixed"), reg(), fld()]))
        self.assertIn("BAD_WIDTH", codes([block(), reg(widthBits=0), fld()]))
        self.assertIn("BAD_STRIDE", codes([block(), reg(count=4), fld()]))
        self.assertIn("BAD_STRIDE", codes([block(), reg(count=4, strideBytes=2), fld()]))
        self.assertEqual(codes([block(), reg(count=4, strideBytes=4), fld()]), [])
        self.assertIn("BAD_COUNT", codes([block(), reg(count=0), fld()]))
        self.assertIn("BAD_BASE", codes([block(baseBytes=True), reg(), fld()]))

    def test_alias_and_unknown_policy(self):
        self.assertIn("ALIAS_TARGET_MISSING", codes([block(), reg(aliasRef="REG-NONE"), fld()]))
        self.assertIn("ALIAS_TARGET_MISSING", codes([block(), reg(aliasRef="REG-STATUS"), fld()]))
        self.assertIn("UNKNOWN_POLICY", codes([block(), reg(), fld(swWritePolicy="W0C")]))
        self.assertEqual(codes([block(), reg(), fld(swWritePolicy="unknown")]), [])

    def test_element_address_is_arbitrary_precision_and_bounded(self):
        b, r = block(baseBytes=1 << 70), reg(count=4, strideBytes=0x20)
        self.assertEqual(sm.element_address(b, r, 3), (1 << 70) + 0x10 + 3 * 0x20)
        self.assertEqual(sm.element_address(b, reg(), 0), (1 << 70) + 0x10)
        for bad in (-1, 4, True):
            with self.assertRaises(ValueError):
                sm.element_address(b, r, bad)


class RegisterMapLoader(unittest.TestCase):
    def load(self, records, **kw):
        import model_loader
        return model_loader.load_register_map_candidate(records, SNAP, PROF, **kw)

    def test_valid_records_load(self):
        result = self.load([block(), reg(), fld()], known_anchor_ids={"ANC-1"})
        self.assertEqual(result, {"ok": True, "diagnostics": [], "unknownResetFields": []})

    def test_unknown_reset_bits_are_reported_not_filled(self):
        result = self.load([block(), reg(), fld(lsb=0, msb=0, resetValue=0, resetKnownMask=0)])
        self.assertTrue(result["ok"])
        self.assertEqual(result["unknownResetFields"], ["FLD-IRQ"])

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
