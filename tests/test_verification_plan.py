import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import verification_plan
from api_read import View


class PlanTests(unittest.TestCase):
    def test_pattern_links_are_explicit_profile_scoped_and_bounded(self):
        patterns = [dict(id="P%02d" % i, profiles=["p"], lifecycle="draft",
                         expected=[dict(obligationRefs=["O", "O"]), dict(obligationRefs=["O"])])
                    for i in range(21)]
        patterns.append(dict(id="OTHER", profiles=["q"], expected=[dict(obligationRefs=["O"])]))
        links = verification_plan.pattern_links(SimpleNamespace(profile="p", by_kind={"VerificationPattern": patterns}))
        self.assertEqual(links["O"]["count"], 21)
        self.assertEqual(len(links["O"]["patterns"]), 20)
        self.assertEqual(links["O"]["patterns"][0]["checkpointCount"], 2)
        self.assertNotIn("missing", links)

    def test_only_reviewed_current_obligations_resolve_a_cell(self):
        req = dict(id="REQ-A", verificationScope="leaf", lifecycle="approved",
                   applicability=dict(profiles=["p"]), acceptance=[dict(id="AC-A")])
        def ob(id, viewpoint, state, **extra):
            return dict(id=id, requirementId="REQ-A", acceptanceId="AC-A", viewpoint=viewpoint,
                        viewpointVersion=1, profileId="p", lifecycle="approved",
                        applicability=state, reason="reason", **extra)
        obligations = [ob("O1", "FUNC", "applicable"), ob("O2", "BND", "NA"),
                       ob("O3", "CONC", "applicable"), ob("O4", "CONC", "NA"),
                       ob("O5", "RST", "NA", reviewId="OLD")]
        model = SimpleNamespace(profile="p", by_kind={"Requirement": [req], "VerificationObligation": obligations},
            reviews={key: dict(id="R-" + key, decision="approved") for key in ("O1", "O2", "O4", "O5")})
        plan = verification_plan.build(model)
        states = {c["viewpoint"]: c["state"] for c in verification_plan.page(plan, 0, 1)[0]["cells"]}
        self.assertEqual((states["FUNC"], states["BND"], states["CONC"], states["RST"], states["SEQ"]),
                         ("applicable", "NA", "conflict", "candidate", "not_assessed"))
        self.assertEqual(sum(plan["counts"].values()), plan["denominator"])
        self.assertEqual(plan["denominator"], 17)
        self.assertEqual(plan["unplannedCount"], 2)
        self.assertEqual(plan["unplannedRows"], [("REQ-A", "AC-A")])
        with self.assertRaises(ValueError):
            verification_plan.page(plan, -1, 1)

    def test_fixture_route_pages_the_same_snapshot(self):
        model = model_loader.load(ROOT / "examples" / "sync_fifo")
        view = View(model)
        query = dict(profile=model.profile, snapshot=view.snapshot, limit="1")
        code, first = view.get("/api/v1/verification-plan", query)
        self.assertEqual(code, 200, first)
        self.assertEqual(len(first["data"]["rows"]), 1)
        self.assertTrue(first["data"]["rows"][0]["acceptance"]["expected"])
        self.assertEqual(first["data"]["denominator"], first["data"]["total"] * 17)
        self.assertTrue(first["nextCursor"])
        code, second = view.get("/api/v1/verification-plan", dict(query, cursor=first["nextCursor"]))
        self.assertEqual(code, 200, second)
        self.assertNotEqual(first["data"]["rows"][0], second["data"]["rows"][0])
        self.assertEqual(view.get("/api/v1/verification-plan", dict(query, snapshot="0" * 64))[0], 409)
