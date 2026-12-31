"""#303 / docs/37 §8.4: register map view model (candidate contract)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import register_map_view as rmv

STATUS = dict(id="R-STATUS", name="STATUS", offsetBytes=0x10, widthBits=32, count=1, links=dict(rtl=["RTL-1"], spec=["ANC-1"]),
              fields=[dict(name="IRQ_PENDING", lsb=0, msb=0, access="W1C", resetValue=0, resetKnownMask=1, anchorRef="ANC-1")])


def block(**kw):
    return dict(id="B", snapshot="S1", profile="P1", baseBytes=0x1000, registers=[STATUS], **kw)


class View(unittest.TestCase):
    def test_field_links_preserve_exact_ranges_without_using_register_links(self):
        reg = dict(STATUS, fields=[dict(name="F", lsb=0, msb=0, links={
            "rtl": [{"artifactRef": "RTL-2", "startLine": 51, "endLine": 54}], "spec": []})])
        field = rmv.build_register_map_view(dict(block(), registers=[reg]))["registers"]["R-STATUS"]["fields"][0]
        self.assertEqual(field["linkScope"], "field")
        self.assertEqual(field["links"]["rtl"]["targets"][0]["startLine"], 51)
        self.assertEqual(field["links"]["spec"]["status"], "unknown")

    def test_out_of_range_field_never_allocates_a_giant_mask(self):
        from sael.core.register_map_view import _register
        result = _register(dict(id="R", widthBits=8, fields=[
            dict(name="bad", lsb=0, msb=10**9, resetValue=0, resetKnownMask=0)]))
        self.assertEqual(result["fields"][0]["reset"]["known"], "unknown")
        self.assertIn("OUT_OF_RANGE", [f["code"] for f in result["findings"]])

    def test_oversized_and_overlapping_arrays_are_reported(self):
        b = block()
        b["registers"] = [dict(STATUS, count=rmv.MAX_ADDRESS_ROWS + 1, strideBytes=4)]
        v = rmv.build_register_map_view(b)
        self.assertFalse(v["complete"])
        self.assertEqual((v["rows"], v["diagnostics"][0]["code"]), ([], "ADDRESS_ROW_LIMIT"))
        b["registers"] = [dict(STATUS, count=2, strideBytes=2)]
        self.assertIn("ARRAY_ADDRESS_OVERLAP", [d["code"] for d in rmv.build_register_map_view(b)["diagnostics"]])

    def test_address_table_and_msb_left_band(self):
        v = rmv.build_register_map_view(block())
        self.assertEqual(v["rows"][0]["address"], 0x1010)
        band = v["registers"]["R-STATUS"]["band"]
        self.assertEqual([(c["msb"], c["lsb"], c["kind"]) for c in band], [(31, 1, "unspecified"), (0, 0, "field")])

    def test_missing_bits_never_reserved_and_links_unknown(self):
        r = rmv.build_register_map_view(block())["registers"]["R-STATUS"]
        self.assertNotIn("reserved", str(r["band"]))
        self.assertEqual(r["links"]["ral"]["status"], "unknown")
        self.assertEqual(r["links"]["rtl"]["status"], "linked")

    def test_mirror_and_actual_are_separate(self):
        b = block()
        b["registers"] = [dict(STATUS, mirror=dict(value=1))]
        r = rmv.build_register_map_view(b)["registers"]["R-STATUS"]["values"]
        self.assertEqual((r["mirror"]["value"], r["actual"]["value"], r["actual"]["known"], r["match"]), (1, None, False, None))
        b["registers"] = [dict(STATUS, mirror=dict(value=1), actual=dict(value=0))]
        self.assertFalse(rmv.build_register_map_view(b)["registers"]["R-STATUS"]["values"]["match"])

    def test_array_stride_and_unknown_stride(self):
        b = block()
        b["registers"] = [dict(STATUS, count=3, strideBytes=0x20)]
        self.assertEqual([r["address"] for r in rmv.build_register_map_view(b)["rows"]], [0x1010, 0x1030, 0x1050])
        b["registers"] = [dict(STATUS, count=2)]
        v = rmv.build_register_map_view(b)
        self.assertEqual((v["rows"], v["diagnostics"][0]["code"]), ([], "STRIDE_UNKNOWN"))

    def test_overlap_versus_declared_alias(self):
        other = dict(STATUS, id="R-2", name="S2", offsetBytes=0x12)
        b = block()
        b["registers"] = [STATUS, other]
        self.assertEqual(rmv.build_register_map_view(b)["diagnostics"][0]["code"], "ADDRESS_OVERLAP")
        b["registers"] = [STATUS, dict(other, aliasRef="R-STATUS")]
        self.assertEqual(rmv.build_register_map_view(b)["diagnostics"][0]["code"], "ALIAS_RANGE_MISMATCH")

    def test_declared_alias_requires_identical_range(self):
        b = block()
        b["registers"] = [STATUS, dict(STATUS, id="R-ALIAS", name="ALIAS", aliasRef="R-STATUS")]
        self.assertEqual([d["code"] for d in rmv.build_register_map_view(b)["diagnostics"]], ["DECLARED_ALIAS"])
        b["registers"] = [STATUS, dict(STATUS, id="R-ALIAS", name="ALIAS", widthBits=16, aliasRef="R-STATUS")]
        self.assertEqual([d["code"] for d in rmv.build_register_map_view(b)["diagnostics"]], ["ALIAS_RANGE_MISMATCH"])

    def test_profile_mismatch_and_bad_input(self):
        self.assertEqual(rmv.build_register_map_view(block(), profile="P2")["status"], "profile_mismatch")
        self.assertEqual(rmv.build_register_map_view(dict(baseBytes=-1))["status"], "invalid")
        with self.assertRaises(ValueError):
            rmv.build_register_map_view(block(), radix="oct")

    def test_matching_profile_and_snapshot_are_carried_and_versions_not_mixed(self):
        v = rmv.build_register_map_view(block(), profile="P1")
        self.assertEqual((v["status"], v["profile"], v["snapshot"]), ("ok", "P1", "S1"))
        v2 = rmv.build_register_map_view(dict(block(), snapshot="S2"))
        self.assertEqual(v2["snapshot"], "S2")
        self.assertEqual(rmv.build_register_map_view(dict(block(), profile=None), profile="P1")["status"], "profile_mismatch")

    def test_unknown_reset_never_shown_as_a_value(self):
        b = block()
        b["registers"] = [dict(STATUS, fields=[dict(STATUS["fields"][0], resetKnownMask=0)])]
        r = rmv.build_register_map_view(b)["registers"]["R-STATUS"]["fields"][0]["reset"]
        self.assertIsNone(r["value"])
        self.assertIn("RESET_UNKNOWN", [f["code"] for f in rmv.build_register_map_view(b)["registers"]["R-STATUS"]["findings"]])

    def test_reset_unknown_and_zero_differ_and_radix(self):
        b = block()
        b["registers"] = [dict(STATUS, fields=[dict(STATUS["fields"][0], resetKnownMask=0)])]
        self.assertEqual(rmv.build_register_map_view(b)["registers"]["R-STATUS"]["fields"][0]["reset"]["known"], "none")
        self.assertEqual(rmv.build_register_map_view(block())["registers"]["R-STATUS"]["fields"][0]["reset"], dict(known="full", value=0))
        self.assertEqual(rmv.build_register_map_view(block(), radix="dec")["rows"][0]["addressText"], str(0x1010))

    def test_reset_out_of_range_is_reported_not_hidden(self):
        b = block()
        b["registers"] = [dict(STATUS, fields=[dict(STATUS["fields"][0], resetValue=2, resetKnownMask=1)])]
        r = rmv.build_register_map_view(b)["registers"]["R-STATUS"]
        self.assertIn("RESET_OUT_OF_RANGE", [f["code"] for f in r["findings"]])
        self.assertIsNone(r["fields"][0]["reset"]["value"])

    def test_snapshot_must_match_requested(self):
        self.assertEqual(rmv.build_register_map_view(block(), snapshot="S2")["status"], "snapshot_mismatch")
        v = rmv.build_register_map_view(block(), snapshot="S1")
        self.assertEqual((v["status"], v["addressUnit"]), ("ok", "byte"))

    def test_bad_field_range_reported_not_crashing(self):
        b = block()
        b["registers"] = [dict(STATUS, fields=[dict(name="X", lsb=40, msb=41, access="RW")])]
        r = rmv.build_register_map_view(b)["registers"]["R-STATUS"]
        self.assertIn("OUT_OF_RANGE", [f["code"] for f in r["findings"]])


if __name__ == "__main__":
    unittest.main()
