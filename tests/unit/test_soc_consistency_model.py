import copy
import unittest

import model_loader

D = "a" * 64
COMMON = dict(schemaVersion=1, snapshotId="S1", profileId="default", instanceScope=["TOP"], lifecycle="draft")


def contract(**kw):
    base = dict(COMMON, kind="IntegrationContract", id="IC-1", topRef="TOP", ipBindings=["IPB-1"],
                connectionRefs=[], addressSpaceRefs=[], domainRefs=[], powerRefs=[],
                interruptRoutes=[], performanceBudgets=[], profileRef="P1")
    base.update(kw)
    return base


def binding(**kw):
    base = dict(COMMON, kind="IpBinding", id="IPB-1", instanceRef="TOP", definitionRef="DEF-1",
                versionDigest=D, profileRef="P1", contractRefs=[])
    base.update(kw)
    return base


def finding(**kw):
    base = dict(COMMON, kind="Finding", id="F-1", ruleId="width_mismatch", affectedRefs=["TOP"],
                sourceAnchors=["A-1"], classification="unknown", dependencyRefs=[])
    base.update(kw)
    return base


def codes(records):
    return [p["code"] for p in model_loader.load_soc_candidates(records)[1]]


class SocConsistencyModelTest(unittest.TestCase):
    def test_top_and_bound_instances_must_belong_to_contract_scope(self):
        self.assertIn("top_outside_scope", codes([contract(topRef="OTHER"), binding()]))
        self.assertIn("binding_outside_scope", codes([contract(), binding(instanceRef="OTHER", instanceScope=["OTHER"])]))

    def test_valid_records(self):
        accepted, problems = model_loader.load_soc_candidates([contract(), binding(), finding()])
        self.assertEqual((len(accepted), problems), (3, []))

    def test_empty_refs_differ_from_missing(self):
        r = contract()
        del r["powerRefs"]
        self.assertEqual(codes([r]), ["schema"])

    def test_schema_rejections(self):
        bad = [
            {k: v for k, v in binding().items() if k != "versionDigest"},
            binding(versionDigest="XYZ"),
            dict(binding(), extra=1),
            dict(finding(), affectedRefs=[]),
            dict(finding(), classification="Bad Value"),
            dict(finding(), kind="Other"),
            dict(contract(), snapshotId=""),
            "text",
        ]
        for r in bad:
            self.assertEqual(codes([r])[0] in ("schema", "not_object"), True, r)

    def test_duplicate_id(self):
        self.assertEqual(codes([binding(), binding()]), ["duplicate_id"])
        accepted, problems = model_loader.load_soc_candidates([contract(), binding(), binding(versionDigest="b" * 64)])
        self.assertNotIn("IPB-1", [r["id"] for r in accepted])
        self.assertIn("unresolved_ip_binding", [p["code"] for p in problems])

    def test_unresolved_and_wrong_kind_binding(self):
        self.assertEqual(codes([contract()]), ["unresolved_ip_binding"])
        self.assertEqual(codes([contract(), finding(id="IPB-1")]), ["ref_kind_mismatch"])

    def test_snapshot_and_profile_differences(self):
        self.assertEqual(codes([contract(), binding(snapshotId="S2")]), ["snapshot_or_profile_mismatch"])
        self.assertEqual(codes([contract(), binding(profileId="other")]), ["snapshot_or_profile_mismatch"])
        self.assertEqual(codes([contract(), binding(profileRef="P2")]), ["contract_profile_mismatch"])

    def test_finding_anchor_rules(self):
        self.assertEqual(codes([finding(sourceAnchors=[])]), ["missing_anchor_not_declared"])
        self.assertEqual(codes([finding(sourceAnchors=[], missingEvidence=True)]), [])
        self.assertEqual(codes([finding(missingEvidence=True)]), ["missing_evidence_contradiction"])
        self.assertEqual(codes([finding(dependencyRefs=["F-1"])]), ["self_dependency"])

    def test_unknown_judgement_contract(self):
        j = model_loader.soc_finding_judgement
        self.assertEqual(j(finding(classification="width_mismatch")), "width_mismatch")
        self.assertEqual(j(finding(classification="unknown")), "unknown")
        self.assertEqual(j(finding(classification="width_mismatch", sourceAnchors=[], missingEvidence=True)), "unknown")
        self.assertEqual(j(finding(classification="width_mismatch", sourceAnchors=[])), "unknown")
        self.assertEqual(j(contract()), "unknown")
        self.assertEqual(j("text"), "unknown")
        self.assertEqual(j({"kind": "Finding"}), "unknown")

    def test_binding_instance_scope(self):
        self.assertEqual(codes([binding(instanceScope=["OTHER"])]), ["instance_outside_scope"])

    def test_input_not_mutated(self):
        records = [contract(), binding()]
        before = copy.deepcopy(records)
        model_loader.load_soc_candidates(records)
        self.assertEqual(records, before)


if __name__ == "__main__":
    unittest.main()
