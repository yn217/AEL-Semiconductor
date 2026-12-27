import unittest
from sael.core.register_field_projection import register_field_projection


class RegisterProjectionTests(unittest.TestCase):
    def records(self):
        common = dict(snapshotId="S", profileId="default", sourceAnchors=["A"])
        return [dict(common, id="B", kind="RegisterBlock", baseBytes=0, addressBits=16,
                     busBits=32, endianness="little", alignmentBytes=4, registerRefs=["R"]),
                dict(common, id="R", kind="Register", offsetBytes=0, widthBits=32,
                     count=1, fieldRefs=["F"]),
                dict(common, id="F", kind="Field", lsb=0, msb=3, resetValue=10,
                     resetKnownMask=5, swReadPolicy="RO", swWritePolicy="W1C",
                     hwEffects=[], updateRules=[])]

    def test_mask_and_context(self):
        records = self.records()
        result = register_field_projection(records, "S", "default", {"A"})
        self.assertEqual(result["fields"][0]["resetBitsLsbFirst"], [0, None, 0, None])
        records[-1]["profileId"] = "other"
        result = register_field_projection(records, "S", "default", {"A"})
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["fields"], [])
