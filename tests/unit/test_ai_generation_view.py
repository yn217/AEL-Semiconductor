import unittest
from types import SimpleNamespace

from ai_generation_view import page


class GenerationViewTests(unittest.TestCase):
    def test_scoped_projection_and_paging(self):
        req = dict(id="R", kind="Requirement", verificationScope="leaf", statement="source",
                   acceptance=[dict(id="AC")], sourceAnchors=["A", "missing", "RA"])
        ob = dict(id="O", requirementId="R", acceptanceId="AC", profileId="P",
                  viewpoint="BND", viewpointVersion=1, applicability="applicable", sourceAnchorRefs=["A", "RA"])
        records = {"R": req, "A": dict(kind="Anchor", artifact="SPEC"), "RA": dict(kind="Anchor", artifact="RTL"),
                   "SPEC": dict(kind="Artifact", artifactKind="spec"), "RTL": dict(kind="Artifact", artifactKind="rtl")}
        model = SimpleNamespace(profile="P", records=records, resolved={"A", "RA"},
                                by_kind={"VerificationObligation": [ob, dict(ob, id="O2"), dict(ob, id="other", profileId="Q")]})
        data = page(model, "R", 0, 1)
        self.assertEqual((data["total"], data["nextOffset"]), (2, 1))
        self.assertEqual(data["targets"][0]["specAnchors"], ["A"])
        self.assertEqual(data["results"], [])
        self.assertFalse(data["executionAvailable"])
        with self.assertRaises(ValueError):
            page(model, "unknown")

    def test_rtl_anchor_is_not_an_approved_spec_anchor(self):
        req = dict(id="R", kind="Requirement", verificationScope="leaf", statement="source",
                   acceptance=[dict(id="AC")], sourceAnchors=["RA"])
        ob = dict(id="O", requirementId="R", acceptanceId="AC", profileId="P",
                  viewpoint="BND", viewpointVersion=1, applicability="applicable", sourceAnchorRefs=["RA"])
        records = {"R": req, "RA": dict(kind="Anchor", artifact="RTL"), "RTL": dict(kind="Artifact", artifactKind="rtl")}
        model = SimpleNamespace(profile="P", records=records, resolved={"A", "RA"}, by_kind={"VerificationObligation": [ob]})
        self.assertEqual(page(model, "R")["targets"][0]["specAnchors"], [])

    def test_requirement_anchor_is_not_inherited_by_obligation(self):
        req = dict(id="R", kind="Requirement", verificationScope="leaf", statement="source",
                   acceptance=[dict(id="AC")], sourceAnchors=["A"])
        ob = dict(id="O", requirementId="R", acceptanceId="AC", profileId="P",
                  viewpoint="BND", viewpointVersion=1, applicability="applicable")
        records = {"R": req, "A": dict(kind="Anchor", artifact="SPEC"), "SPEC": dict(kind="Artifact", artifactKind="spec")}
        model = SimpleNamespace(profile="P", records=records, resolved={"A", "RA"}, by_kind={"VerificationObligation": [ob]})
        target = page(model, "R")["targets"][0]
        self.assertEqual((target["state"], target["specAnchors"]), ("insufficient_material", []))

    def test_unresolved_spec_anchor_is_not_approved_evidence(self):
        req = dict(id="R", kind="Requirement", verificationScope="leaf",
                   acceptance=[dict(id="AC")], sourceAnchors=["A"])
        ob = dict(id="O", requirementId="R", acceptanceId="AC", profileId="P",
                  viewpoint="BND", viewpointVersion=1, applicability="applicable", sourceAnchorRefs=["A"])
        records = {"R": req, "A": dict(kind="Anchor", artifact="SPEC"),
                   "SPEC": dict(kind="Artifact", artifactKind="spec")}
        model = SimpleNamespace(profile="P", records=records, resolved=set(),
                                by_kind={"VerificationObligation": [ob]})
        target = page(model, "R")["targets"][0]
        self.assertEqual((target["state"], target["specAnchors"]), ("insufficient_material", []))
