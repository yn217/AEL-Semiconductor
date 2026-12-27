import hashlib
import unittest

from sael.analysis.soc_domain_evidence import DOMAINS, assess


class SocDomainEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.manifest = dict(snapshotId="S", profileId="P", socDigest="SOC",
                             checks={d: ["C"] for d in DOMAINS})
        self.artifacts = {"log": b"fixture"}
        self.records = [dict(id=d, domain=d, checkId="C", snapshotId="S", profileId="P", socDigest="SOC",
                             scope="soc", kind="simulation", artifactRef="log",
                             sha256=hashlib.sha256(b"fixture").hexdigest(), inputDigest="input",
                             reproCommand="fixture", result="pass", actorId="runner", reviewerId="reviewer")
                        for d in DOMAINS]

    def test_all_checks_require_current_soc_evidence(self):
        self.assertEqual(assess(self.manifest, self.records, self.artifacts)["verdict"], "pass")
        self.records[0]["kind"] = "design_estimate"
        self.records[1]["kind"] = "eda_report"
        self.records[1]["completeScope"] = False
        self.records[2]["scope"] = "ip"
        self.records[3]["snapshotId"] = "old"
        self.records[4]["reviewerId"] = "runner"
        self.records[5]["sha256"] = "wrong"
        result = assess(self.manifest, self.records, self.artifacts)
        self.assertEqual(result["verdict"], "incomplete")
        self.assertEqual([r["rejected"][0]["reason"] for r in result["checks"]],
                         ["not_execution", "limited_report", "local_scope", "stale",
                          "independent_review_missing", "artifact_unverified"])

    def test_failure_and_missing_are_distinct(self):
        self.records[0]["result"] = "fail"
        result = assess(self.manifest, self.records[:1], self.artifacts)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(result["checks"][1]["status"], "not_run")


if __name__ == "__main__":
    unittest.main()
