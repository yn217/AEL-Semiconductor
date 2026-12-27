import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.core.register_map_view import build_register_map_view
from sael.core.register_link_comparison_candidate import compare_register_links


class RegisterLinkComparisonTest(unittest.TestCase):
    def setUp(self):
        block = dict(id="B", snapshot="S", profile="P", baseBytes=0, registers=[
            dict(id="R", name="R", offsetBytes=0, widthBits=8, count=1,
                 links=dict(rtl=["rtl1"], ral=["ral1"]), mirror=dict(value=7),
                 fields=[dict(name="F", lsb=0, msb=0, access="RW", resetValue=0,
                              resetKnownMask=1, links=dict(fw=["fw1"]))])])
        self.view = build_register_map_view(block)
        attrs = {"widthBits": 8, "fields.F.lsb": 0, "fields.F.msb": 0,
                 "fields.F.access": "RW", "fields.F.reset": 0}
        self.sources = dict(rtl=dict(rtl1=dict(snapshot="S", profile="P", attributes=attrs)),
                            ral=dict(ral1=dict(snapshot="S", profile="P", attributes=dict(attrs, widthBits=16))),
                            fw=dict(fw1=dict(snapshot="S", profile="P", attributes=attrs)))

    def compare(self, **kw):
        return compare_register_links(self.view, self.sources, **dict(dict(snapshot="S", profile="P"), **kw))

    def test_matches_mismatches_and_mirror_separation(self):
        links = self.compare()["registers"]["R"]
        self.assertEqual(links["rtl"][0]["status"], "match")
        self.assertEqual(links["ral"][0]["status"], "mismatch")
        self.assertEqual(links["fw"][0]["status"], "match")
        self.assertEqual(links["spec"][0]["status"], "unknown")
        self.assertIsNone(self.view["registers"]["R"]["values"]["actual"]["value"])

    def test_missing_attributes_and_wrong_source_version(self):
        self.sources["rtl"]["rtl1"]["profile"] = "P2"
        self.sources["fw"]["fw1"]["attributes"] = {}
        links = self.compare()["registers"]["R"]
        self.assertEqual((links["rtl"][0]["status"], links["fw"][0]["status"]), ("unknown", "unknown"))

    def test_wrong_view_scope_is_rejected(self):
        self.assertEqual(self.compare(snapshot="S2")["status"], "scope_mismatch")
        self.assertEqual(self.compare(profile="P2")["registers"], {})


if __name__ == "__main__":
    unittest.main()
