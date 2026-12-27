import unittest
from types import SimpleNamespace
from sael.verification.uvm_environment_view import registered_run


class RegisteredRunTest(unittest.TestCase):
    def test_profile_freshness_and_evidence_are_independent_of_connections(self):
        record = dict(kind="EvidenceRun", runId="run1", profileId="P", provenance="imported",
                      results=[dict(patternId="VP", checkpointId="CP", status="pass",
                                    artifactId="LOG", span={"startLine": 1})])
        model = SimpleNamespace(records={"RUN": record}, profile="P", runs={"RUN": "current"},
                                sources={"LOG": object()})
        result = registered_run(model, "RUN")
        self.assertEqual(result["connections"], "unavailable")
        self.assertEqual(result["results"][0]["status"], "pass")
        self.assertIsNotNone(result["results"][0]["span"])
        model.runs["RUN"] = "stale"
        self.assertIsNone(registered_run(model, "RUN")["results"][0]["span"])
        model.profile = "other"
        self.assertIsNone(registered_run(model, "RUN"))
        self.assertIsNone(registered_run(model, "missing"))


if __name__ == "__main__":
    unittest.main()
