import unittest

from test_address_space_model import space, region, translation, access
from sael.core.address_scoped_catalog import address_catalog


def check(records, **kw):
    args = dict(snapshot="SNAP-1", profile="default", instance_path=["top"], anchor_ids={"ANC-ADDR"})
    args.update(kw)
    return address_catalog(records, **args)


class AddressScopedCatalogTest(unittest.TestCase):
    def test_current_graph_and_unknown_fields(self):
        records = [space(["REG-1"]), region("REG-1", "0", "16", translationRef="TR-1"), translation(), access()]
        refs = {"targetRef": [dict(id="TGT-A", baseSnapshotId="SNAP-1", profileId="default")]}
        result = check(records, references=refs)
        self.assertEqual(result["status"], "candidate")
        self.assertEqual(result["unchecked"], [])
        self.assertEqual(result["records"]["REG-1"]["priority"], {"state": "unknown"})
        self.assertFalse(result["approved"])

    def test_duplicate_region_cannot_resolve_space(self):
        result = check([space(["REG-1"]), region("REG-1", "0", "16"), region("REG-1", "32", "16")])
        self.assertEqual(result["records"], {})
        self.assertIn("duplicate-id", [f["code"] for f in result["findings"]])
        self.assertIn("unresolved-ref", [f["code"] for f in result["findings"]])

    def test_foreign_anchor_target_and_scope_are_rejected(self):
        records = [space(["REG-1"]), region("REG-1", "0", "16")]
        self.assertEqual(check(records, anchor_ids={"OTHER"})["records"], {})
        self.assertEqual(check(records, instance_path=["other"])["records"], {})
        refs = {"targetRef": [dict(id="TGT-A", baseSnapshotId="OLD", profileId="default")]}
        self.assertIn("external-ref-unresolved", [f["code"] for f in check(records, references=refs)["findings"]])
        self.assertTrue(check(records)["unchecked"])


if __name__ == "__main__":
    unittest.main()
