import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import semiconductor_model as model


class RegisterMapRecordOrderTests(unittest.TestCase):
    def test_field_ownership_does_not_depend_on_record_order(self):
        common = dict(snapshotId="S", profileId="P", sourceAnchors=["ANC-1"])
        block = dict(common, id="B", kind="RegisterBlock", baseBytes=0, addressBits=16, busBits=32,
                     endianness="little", alignmentBytes=4, registerRefs=["R"])
        register = dict(common, id="R", kind="Register", offsetBytes=0, widthBits=32, count=1, fieldRefs=["F"])
        field = dict(common, id="F", kind="Field", lsb=0, msb=0, resetValue=0, resetKnownMask=0,
                     swReadPolicy="RO", swWritePolicy="W1C", hwEffects=[], updateRules=[])
        for records in ([block, register, field], [field, block, register], [register, field, block]):
            with self.subTest(order=[r["id"] for r in records]):
                self.assertEqual(model.validate_register_map(records, "S", "P", anchor_ids={"ANC-1"}), [])
        register["fieldRefs"] = []
        errors = model.validate_register_map([field, block, register], "S", "P", anchor_ids={"ANC-1"})
        self.assertIn("FIELD_ORPHAN", [e["code"] for e in errors])
