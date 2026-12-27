import hashlib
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
    def test_measured_false_alarm_miss_and_duplicates(self):
        gold, run, sources = fixture()
        report = evaluate(gold, run, sources)
        metrics = report["metrics"]
        self.assertEqual(metrics["recall"]["value"], .5)
        self.assertEqual(metrics["controlFalseAlarmRate"]["value"], 1)
        self.assertEqual(metrics["duplicates"], 1)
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


if __name__ == "__main__":
    unittest.main()
