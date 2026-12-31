import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from sael.analysis.soc_domain_evidence import DOMAINS, assess


class SocDomainEvidenceTests(unittest.TestCase):
    def setUp(self):
        scope = dict(instancePath='top.ip0', metricId='M', unit='count', criterionRef='C-v1', inputDigest='input')
        self.manifest = dict(snapshotId="S", profileId="P", socDigest="SOC",
                             checks={d: ["C"] for d in DOMAINS},
                             checkScopes={d: {'C': dict(scope)} for d in DOMAINS})
        self.artifacts = {"log": b"fixture"}
        self.records = [dict(id=d, domain=d, checkId="C", snapshotId="S", profileId="P", socDigest="SOC",
                             scope="soc", kind="simulation", artifactRef="log",
                             sha256=hashlib.sha256(b"fixture").hexdigest(),
                             reproCommand="fixture", result="pass", actorId="runner", reviewerId="reviewer", **scope)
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

    def test_same_metric_from_other_instance_or_criterion_cannot_pass(self):
        self.records[0]['instancePath'] = 'top.ip1'
        self.records[1]['criterionRef'] = 'C-old'
        self.records[2]['unit'] = 'percent'
        self.records[3]['inputDigest'] = 'other-workload'
        result = assess(self.manifest, self.records, self.artifacts)
        self.assertEqual(result['verdict'], 'incomplete')
        self.assertEqual([r['rejected'][0]['reason'] for r in result['checks'][:4]],
                         ['check_scope_mismatch'] * 4)
        with self.assertRaises(ValueError):
            assess(dict(self.manifest, checkScopes={}), self.records, self.artifacts)

    def test_local_bundle_entry_point(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'log').write_bytes(self.artifacts['log'])
            bundle = root / 'bundle.json'
            bundle.write_text(json.dumps(dict(manifest=self.manifest, records=self.records,
                                              artifactPaths={'log': 'log'})), encoding='utf8')
            result = subprocess.run([sys.executable, '-B', '-m', 'sael.analysis.soc_domain_evidence', str(bundle)],
                                    capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(result.stdout)['verdict'], 'pass')


if __name__ == "__main__":
    unittest.main()
