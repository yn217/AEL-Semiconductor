import unittest

from test_ras_contract_model import PROT, FAULT, ERR, mod
from sael.core.ras_scoped_catalog import ras_catalog


def check(records, **kw):
    args = dict(snapshot="SNAP1", profile="default", anchor_ids={"ANC-RAS-1"})
    args.update(kw)
    return ras_catalog(records, **args)


class RasScopedCatalogTest(unittest.TestCase):
    def test_explicit_external_refs_and_unknown_guarantees(self):
        refs = {field: [dict(id=rid, kind=kind, snapshotId="SNAP1", profileId="default",
                             instancePath=["top", "mem"], sourceAnchorRefs=["ANC-RAS-1"])]
                for field, rid, kind in (("protectedRefs", "SIG-DATA", "Signal"), ("eventRef", "EV-1", "FaultEvent"))}
        result = check([mod(PROT, guaranteedDetection="unknown"), FAULT, ERR], references=refs)
        self.assertEqual(result["status"], "candidate")
        self.assertEqual(result["records"]["PROT-1"]["guaranteedDetection"], "unknown")
        self.assertEqual(result["unchecked"], [])
        self.assertFalse(result["approved"])

    def test_foreign_and_duplicate_external_ids_are_not_resolved(self):
        ref = dict(id="SIG-DATA", snapshotId="SNAP1", profileId="default")
        for entries in ([dict(ref, snapshotId="OLD")], [ref, ref]):
            result = check([PROT], references={"protectedRefs": entries})
            self.assertEqual(result["records"], {})
            self.assertIn("RAS-EXTERNAL-REF", [f["code"] for f in result["findings"]])

    def test_external_kind_instance_and_anchor_are_checked(self):
        ref = dict(id="SIG-DATA", kind="Signal", snapshotId="SNAP1", profileId="default",
                   instancePath=["top", "mem"], sourceAnchorRefs=["ANC-RAS-1"])
        for bad in (dict(ref, kind="FaultEvent"), dict(ref, instancePath=["other"]),
                    dict(ref, sourceAnchorRefs=["missing"])):
            self.assertEqual(check([PROT], references={"protectedRefs": [bad]})["records"], {})

    def test_missing_catalog_and_bad_target_are_distinct(self):
        result = check([PROT, FAULT])
        self.assertEqual({r["field"] for r in result["unchecked"]}, {"protectedRefs", "eventRef"})
        self.assertEqual(check([ERR, mod(FAULT, targetRef="EC-1")])["records"], {})
        self.assertEqual(check([PROT], anchor_ids=None)["status"], "unknown")
        self.assertEqual(check([PROT], profile="other")["records"], {})


if __name__ == "__main__":
    unittest.main()
