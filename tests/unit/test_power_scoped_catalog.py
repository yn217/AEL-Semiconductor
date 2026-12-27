import unittest

from test_power_contract_model import bundle, ANCHORS, INSTANCES
from sael.core.power_scoped_catalog import power_catalog


def check(records, **kw):
    args = dict(snapshot="SNAP1", profile="PROF1", anchor_ids=ANCHORS, instance_ids=INSTANCES, layer="spec_intent")
    args.update(kw)
    return power_catalog(records, **args)


class PowerScopedCatalogTest(unittest.TestCase):
    def test_external_refs_and_unknown_facts_remain_distinct(self):
        refs = {field: [dict(id=rid, snapshotId="SNAP1", profileId="PROF1")]
                for field, rid in (("supplyRefs", "VDD-CORE"), ("allowedOperationRefs", "OP-WRITE"),
                                   ("boundaryRef", "BND-OUT"), ("targetRef", "REG-CTX"))}
        result = check(bundle(), references=refs)
        self.assertEqual(result["status"], "candidate")
        self.assertEqual(result["unchecked"], [])
        self.assertIn(("clockPolicy", "unknown"), result["unknownFacts"]["PS-OFF"])
        self.assertIn(("resetPolicy", "not_applicable"), result["unknownFacts"]["PS-OFF"])
        self.assertFalse(result["approved"])

    def test_layer_and_foreign_references_cannot_resolve(self):
        records = bundle()
        records[1]["layer"] = "rtl_extraction"
        self.assertIn("LAYER_MISMATCH", [f["code"] for f in check(records)["findings"]])
        ref = dict(id="VDD-CORE", snapshotId="OLD", profileId="PROF1")
        result = check(bundle(), references={"supplyRefs": [ref]})
        self.assertEqual(result["records"], {})
        self.assertIn("EXTERNAL_REF_UNRESOLVED", [f["code"] for f in result["findings"]])

    def test_missing_catalogs_and_stale_scope(self):
        result = check(bundle())
        self.assertTrue(result["unchecked"])
        self.assertEqual(check(bundle(), snapshot="old")["records"], {})
        self.assertEqual(check(bundle(), anchor_ids=None)["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
