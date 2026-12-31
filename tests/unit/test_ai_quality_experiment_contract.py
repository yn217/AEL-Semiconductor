import hashlib
import unittest

from sael.ai.ai_quality_experiment_contract import (
    check_bound_split, compare_experiment_inputs, gold_digest, guarded_context, validate_gold_evidence)

D = "sha256:" + "a" * 64


def gold(split="evaluation"):
    result = dict(kind="GoldSet", id="G-" + split, version="1", snapshotId="S", profileId="P",
                  cases=[dict(id="CASE-GOLD", targetKey="target/full", authorRef="author",
                              sourceRefs=["SRC"], label="defined", normalControl=False,
                              requiredAnchors=[dict(anchorRef="ANC", role="condition", expectation="full rejects")],
                              alternatives=[], forbiddenCandidates=[], faultInjection=None, disagreements=[])],
                  reviewerRefs=["reviewer"], digest=D, split=split)
    result["digest"] = gold_digest(result)
    return result


def experiment(g, kind):
    return dict(kind="Experiment", id="E-" + kind, goldDigest=g["digest"], baselineKind=kind,
                modelVersion="m1", templateDigest=D, retrievalDigest=D, policyDigest=D,
                limits=dict(maxCalls=20), repeatCount=3, snapshotId="S", profileId="P",
                seed=2, temperature=0.5)


class EvidenceTest(unittest.TestCase):
    def test_source_and_independent_review_binding(self):
        g = gold()
        source = dict(snapshotId="S", profileId="P", origin="source_document", text="full")
        source["contentDigest"] = "sha256:" + hashlib.sha256(b"full").hexdigest()
        sources = {"SRC": source, "ANC": source}
        review = dict(reviewerId="reviewer", snapshotId="S", profileId="P", caseIds=["CASE-GOLD"],
                      sourceRefs=["SRC", "ANC"], decision="approved")
        args = dict(snapshot_id="S", profile_id="P", sources=sources, reviews={"reviewer": review})
        self.assertEqual(validate_gold_evidence(g, **args)["status"], "ready")
        review["sourceRefs"] = ["SRC"]
        self.assertEqual(validate_gold_evidence(g, **args)["status"], "unknown")
        review["sourceRefs"] = ["SRC", "ANC"]
        self.assertEqual(validate_gold_evidence(g, **(args | {"reviews": {}}))["status"], "unknown")
        source["text"] = "modified"
        self.assertEqual(validate_gold_evidence(g, **args)["status"], "invalid")
        g["cases"][0]["label"] = "ambiguous"
        self.assertIn("gold digest mismatch", validate_gold_evidence(g, **args)["errors"])

    def test_abcd_same_input_and_trial_settings(self):
        g = gold()
        runs = [dict(experiment=experiment(g, k), inputDigest=D) for k in "ABCD"]
        self.assertEqual(compare_experiment_inputs(runs, g)["status"], "comparable")
        for field, value in (("seed", 3), ("temperature", 0.2), ("repeatCount", 4), ("profileId", "other")):
            modified = [dict(r, experiment=dict(r["experiment"])) for r in runs]
            modified[1]["experiment"][field] = value
            self.assertEqual(compare_experiment_inputs(modified, g)["status"], "unknown")
        runs[1]["inputDigest"] = "other"
        self.assertEqual(compare_experiment_inputs(runs, g)["status"], "unknown")

    def test_split_and_nested_context(self):
        g = gold()
        with self.assertRaises(ValueError):
            check_bound_split(gold("development"), g)
        dev = gold("development")
        dev["cases"][0]["targetKey"] = "target/empty"
        dev["digest"] = gold_digest(dev)
        check_bound_split(dev, g)
        for purpose in ("generation", "refutation"):
            guarded_context(g, {"source": "ordinary source text"}, purpose=purpose)
            with self.assertRaises(ValueError):
                guarded_context(g, {"nested": [{"text": "contains full rejects"}]}, purpose=purpose)
