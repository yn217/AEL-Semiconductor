import unittest
from types import SimpleNamespace

from ai_generation_view import page


class GenerationViewTests(unittest.TestCase):
    def test_scoped_projection_and_paging(self):
        req = dict(id="R", kind="Requirement", verificationScope="leaf", statement="source",
                   acceptance=[dict(id="AC")], sourceAnchors=["A", "missing"])
        ob = dict(id="O", requirementId="R", acceptanceId="AC", profileId="P",
                  viewpoint="BND", viewpointVersion=1, applicability="applicable")
        model = SimpleNamespace(profile="P", records={"R": req, "A": dict(kind="Anchor")},
                                by_kind={"VerificationObligation": [ob, dict(ob, id="O2"), dict(ob, id="other", profileId="Q")]})
        data = page(model, "R", 0, 1)
        self.assertEqual((data["total"], data["nextOffset"]), (2, 1))
        self.assertEqual(data["targets"][0]["specAnchors"], ["A"])
        self.assertEqual(data["results"], [])
        self.assertFalse(data["executionAvailable"])
        with self.assertRaises(ValueError):
            page(model, "unknown")
