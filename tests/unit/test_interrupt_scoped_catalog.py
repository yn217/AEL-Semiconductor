import unittest

from test_interrupt_contract_model import source, route, exc
from sael.core.interrupt_scoped_catalog import interrupt_catalog


def check(values, **kw):
    options = dict(snapshot="S1", profile="P1", anchor_ids={"ANC-1"})
    options.update(kw)
    return interrupt_catalog(values, **options)


class InterruptScopedCatalogTest(unittest.TestCase):
    def test_field_specific_external_refs_and_unknown_states(self):
        values = [source(domainRef="CLK-1"), route(destinationRef="DST-1"), exc()]
        scope = dict(snapshotId="S1", profileId="P1", instancePath=["top"], sourceAnchorRefs=["ANC-1"])
        refs = {"domainRef": [dict(scope, id="CLK-1", kind="DomainDefinition")],
                "destinationRef": [dict(scope, id="DST-1", kind="Component")]}
        result = check(values, external_refs=refs)
        self.assertEqual(result["status"], "candidate")
        self.assertEqual(set(result["records"]), {"INT-1", "RT-1", "EX-1"})
        self.assertIn("priorityRef", result["states"]["INT-1"]["unknown"])
        self.assertIn("domainCrossingRef", result["states"]["RT-1"]["notApplicable"])
        self.assertFalse(result["approved"])

    def test_wrong_field_foreign_and_duplicate_external_refs_do_not_resolve(self):
        values = [source(domainRef="CLK-1"), route()]
        ref = dict(id="CLK-1", snapshotId="S1", profileId="P1")
        for refs in ({"priorityRef": [ref]}, {"domainRef": [dict(ref, profileId="P2")]},
                     {"domainRef": [ref, ref]}):
            with self.subTest(refs=refs):
                result = check(values, external_refs=refs)
                self.assertEqual(result["records"], {})
                self.assertIn("EXTERNAL_REF_UNRESOLVED", [f["code"] for f in result["findings"]])

    def test_external_kind_instance_and_anchors_are_required(self):
        values = [source(domainRef="CLK-1"), route()]
        ref = dict(id="CLK-1", kind="DomainDefinition", snapshotId="S1", profileId="P1",
                   instancePath=["top"], sourceAnchorRefs=["ANC-1"])
        for bad in (dict(ref, kind="Component"), dict(ref, instancePath=["other"]),
                    dict(ref, sourceAnchorRefs=["missing"])):
            self.assertIn("EXTERNAL_REF_UNRESOLVED", [f["code"] for f in
                          check(values, external_refs={"domainRef": [bad]})["findings"]])
        shared = dict(ref, instancePath=["other"], appliesToInstancePaths=[["top"]])
        self.assertEqual(check(values, external_refs={"domainRef": [shared]})["status"], "candidate")

    def test_missing_scope_and_invalid_links_never_publish(self):
        self.assertEqual(check([source()], anchor_ids=None)["status"], "unknown")
        self.assertEqual(check([source(), dict(route(), snapshotId="S2")])["records"], {})
        self.assertEqual(check([source(), source(), route()])["records"], {})


if __name__ == "__main__":
    unittest.main()
