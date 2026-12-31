import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from sael.ai.quality_evidence import digest, evaluate


def fixture():
    # Synthetic labels exercise the evaluator only. They are not independent gold.
    labels = {"C1": ["R1", "R2"], "C2": []}
    gold = dict(version="fixture-1", snapshotId="S", profileId="P",
                cases=[dict(id="C1", required=[dict(id="R1", role="trigger", alternatives=["read"]),
                                                 dict(id="R2", role="effect", alternatives=["hold"])]),
                       dict(id="C2", required=[], control=True)],
                reviewers=[dict(id=name, labels=labels, labelDigest=digest(labels)) for name in ("A", "B")])
    gold["digest"] = digest(gold)
    source = "read hold extra"
    sha = hashlib.sha256(source.encode()).hexdigest()
    candidate = dict(anchor="read", role="trigger", sourceRef="SRC", sourceDigest=sha)
    results = [dict(caseId="C1", status="ok", candidates=[candidate, candidate]),
               dict(caseId="C2", status="ok", candidates=[dict(candidate, anchor="extra")])]
    inputs = dict(units=[dict(unitId="SRC", text=source)])
    run = dict(id="run", generatorId="model", goldDigest=gold["digest"], snapshotId="S", profileId="P",
               modelVersion="fixture", promptVersion="fixture", retrievalDigest="retrieval",
               policyDigest="policy", limits=dict(cases=2), evidenceClass="synthetic_fixture",
               inputPack=inputs, inputDigest=digest(inputs), results=results,
               events=[dict(sequence=i, caseId=r["caseId"], resultDigest=digest(r))
                       for i, r in enumerate(results, 1)])
    return gold, run, {"SRC": source}


class QualityEvidenceTests(unittest.TestCase):
    def test_comparison_preserves_case_misses_and_new_false_alarms(self):
        from sael.ai.quality_evidence import compare_reports
        gold, run, sources = fixture()
        baseline = evaluate(gold, run, sources)
        run['results'][1]['candidates'][0]['anchor'] = 'hold'
        run['events'][1]['resultDigest'] = digest(run['results'][1])
        candidate = evaluate(gold, run, sources)
        self.assertEqual(baseline['cases']['C1']['missedRequired'], ['R2'])
        comparison = compare_reports(baseline, candidate)
        self.assertEqual(comparison['status'], 'compared')
        self.assertIn('C2', comparison['newFalsePositives'])
        candidate['inputDigest'] = 'different'
        self.assertEqual(compare_reports(baseline, candidate)['status'], 'incomparable')

    def test_evidence_must_be_supplied_as_raw_input(self):
        gold, run, sources = fixture()
        run["inputPack"]["units"][0]["representation"] = "summary"
        run["inputDigest"] = digest(run["inputPack"])
        report = evaluate(gold, run, sources)
        self.assertEqual(report["metrics"]["recall"]["value"], 0)
        self.assertEqual({f["reason"] for f in report["provenanceFailures"]}, {"source_not_in_input"})

    def test_nested_gold_leak_is_rejected(self):
        gold, run, sources = fixture()
        run["inputPack"]["metadata"] = {"nested": [gold["digest"]]}
        run["inputDigest"] = digest(run["inputPack"])
        with self.assertRaisesRegex(ValueError, "gold leaked"):
            evaluate(gold, run, sources)

    def test_measured_false_alarm_miss_and_duplicates(self):
        gold, run, sources = fixture()
        report = evaluate(gold, run, sources)
        metrics = report["metrics"]
        self.assertEqual(metrics["recall"]["value"], .5)
        self.assertEqual(metrics["controlFalseAlarmRate"]["value"], 1)
        self.assertEqual(metrics["duplicates"], 1)
        self.assertEqual(metrics["falsePositives"], 1)
        self.assertEqual(metrics["missedRequired"], 1)
        self.assertEqual(metrics["precision"]["value"], .5)
        self.assertFalse(report["independentlyAuthenticated"])
        self.assertEqual(report["evidenceClass"], "synthetic_fixture")

    def test_modified_log_and_unresolved_disagreement_rejected(self):
        gold, run, sources = fixture()
        run["events"][0]["resultDigest"] = "changed"
        with self.assertRaisesRegex(ValueError, "execution log"):
            evaluate(gold, run, sources)
        gold, run, sources = fixture()
        labels = {"C1": ["R1"], "C2": []}
        gold["reviewers"][1] = dict(id="B", labels=labels, labelDigest=digest(labels))
        gold.pop("digest")
        gold["digest"] = digest(gold)
        run["goldDigest"] = gold["digest"]
        with self.assertRaisesRegex(ValueError, "disagreement"):
            evaluate(gold, run, sources)

    def test_missing_source_is_not_a_hit(self):
        gold, run, _ = fixture()
        report = evaluate(gold, run, {})
        self.assertEqual(report["metrics"]["recall"]["value"], 0)
        self.assertEqual(len(report["provenanceFailures"]), 3)
        self.assertEqual(report["metrics"]["provenanceFailures"], 3)
        self.assertEqual({f["reason"] for f in report["provenanceFailures"]}, {"source_missing"})

    def test_failed_response_is_not_a_hit_and_cli_reads_fixed_labels(self):
        gold, run, sources = fixture()
        run["results"][0]["status"] = "failed"
        run["events"][0]["resultDigest"] = digest(run["results"][0])
        report = evaluate(gold, run, sources)
        self.assertEqual(report["metrics"]["recall"]["value"], 0)
        self.assertEqual(report["metrics"]["missedRequired"], 2)
        self.assertEqual(report["metrics"]["unprocessedCases"], 1)
        with TemporaryDirectory() as folder:
            paths = [Path(folder) / name for name in ("gold.json", "run.json", "sources.json")]
            for path, value in zip(paths, (gold, run, sources)):
                path.write_text(json.dumps(value), encoding="utf8")
            result = subprocess.run([sys.executable, "-m", "sael.ai.quality_evidence", *map(str, paths)],
                                    capture_output=True, text=True, encoding="utf8")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), report)
            paths[0].write_text("{}", encoding="utf8")
            failed = subprocess.run([sys.executable, "-m", "sael.ai.quality_evidence", *map(str, paths)],
                                    capture_output=True, text=True, encoding="utf8")
            self.assertEqual((failed.returncode, failed.stdout), (2, ""))


if __name__ == "__main__":
    unittest.main()
