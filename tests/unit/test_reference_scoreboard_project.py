import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from sael.server.api_read import View
from sael.verification import reference_scoreboard as sb
from sael.verification.reference_scoreboard_project import project_view


class RegisteredScoreboardTest(unittest.TestCase):
    def test_pinned_project_read_and_candidate_policy(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(project_view(root, "S", "P")["registration"]["status"], "unknown")
            path = root / "analysis" / "reference-scoreboard.json"
            path.parent.mkdir()
            scope = dict(snapshotId="S", profileId="P", runId="R", modelVersionDigest="v1")
            model = dict(scope, versionDigest="v1", policy=dict(identityScope="per-id", matchingRule="key+epoch",
                orderingRule=dict(sameId="ordered", crossId="free"), resetRule="flush",
                fieldRules=[dict(fieldRef="v", metric="exact")]), events=[
                    dict(scope, kind="accept", time=1, key="k", fields={"v": 0}, origin="spec", sourceRefs=["REQ"]),
                    dict(scope, kind="response", time=2, key="k", fields={"v": 0}, ref="A")])
            data = dict(kind="reference-scoreboard-candidate", model=model, evidence=[
                dict(id="E", snapshotId="S", profileId="P", status="pass", modelVersionDigest="v1",
                     provenance="synthetic")])
            path.write_text(json.dumps(data), encoding="utf8")
            result = project_view(root, "S", "P")
            self.assertEqual(result["registration"]["status"], "ok")
            self.assertEqual(result["matching"]["results"][0]["classification"], "match")
            self.assertFalse(result["matching"]["executionEvidence"])
            self.assertEqual(result["evidence"][0]["state"], "excluded")
            model["versionDigest"] = "v2"
            path.write_text(json.dumps(data), encoding="utf8")
            self.assertEqual(project_view(root, "S", "P")["matching"]["reason"], "event_model_version_unverified")
            self.assertEqual(project_view(root, "S", "Q")["registration"]["status"], "rejected")
            view = View.__new__(View)
            view.model = SimpleNamespace(root=root, profile="P", diagnostics=[])
            view.snapshot = "S"
            status, envelope = view.get("/api/v1/reference-scoreboard/registered", dict(snapshot="S", profile="P"))
            self.assertEqual((status, envelope["data"]["registration"]["status"]), (200, "ok"))

    def test_invalid_numeric_metrics_remain_unknown(self):
        for rule, a, b in ((dict(metric="abs", limit=-1), 1, 1),
                           (dict(metric="rel", limit=1), "x", 1),
                           (dict(metric="ulp", limit="1", format="float64"), 1., 1.)):
            self.assertEqual(sb._compare_field(rule, a, b)[0], "unknown")
        self.assertEqual(sb._compare_field(dict(metric="exact"), True, 1)[0], "mismatch")


if __name__ == "__main__":
    unittest.main()
