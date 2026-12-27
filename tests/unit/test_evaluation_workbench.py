import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import evaluation_workbench as ev


class EvaluationWorkbenchTests(unittest.TestCase):
    def test_independent_count_oracle(self):
        gold = dict(atoms=[dict(id=f"g{i}", features={"condition": i}, evidence=[f"e{i}"],
                                documentId="d") for i in range(200)], obligations={})
        run = dict(predictions=[dict(id=f"p{i}", features={"condition": i}, evidence=[f"e{i}"])
                                for i in range(190)])
        alignment = dict(groups=[dict(goldIds=[f"g{i}"], predictionIds=[f"p{i}"], verdict="FULL",
                                      evidence=[f"e{i}"]) for i in range(170)])
        result = ev.score(gold, run, alignment)["metrics"]
        self.assertAlmostEqual(result["EVAL-001"]["value"], .85)
        self.assertAlmostEqual(result["EVAL-002"]["value"], 170/190)
        self.assertAlmostEqual(result["EVAL-003"]["value"], 340/390)
        self.assertEqual(result["EVAL-030"]["state"], "UNKNOWN")
        self.assertIsNone(ev.ratio(0, 0)["value"])

    def test_reviewed_local_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "spec.md").write_text("source", encoding="utf8")
            (root / "raw.json").write_text(json.dumps(dict(predictions=[
                dict(id="p", features={"action": "hold"}, evidence=["e"])])), encoding="utf8")
            doc = dict(id="d", seriesId="series", path="spec.md",
                       sha256=hashlib.sha256((root / "spec.md").read_bytes()).hexdigest())
            scope = dict(documents=[doc])
            def call(op, actor="author", **p):
                return ev.action(root, scope, op, actor, "test", p)
            def register(kind, body):
                pv = call("eval-" + kind + "-preview", **body)
                ident = call("eval-" + kind + "-save", body=body, previewDigest=pv["previewDigest"])["id"]
                rv = call("eval-review-preview", "reviewer", kind=kind, id=ident)
                call("eval-review", "reviewer", kind=kind, id=ident, previewDigest=rv["previewDigest"])
                return ident
            did = register("dataset", dict(revision="1", partition="DEV", documents=[doc],
                atoms=[dict(id="g", documentId="d", features={"action": "hold"}, evidence=["e"])]))
            rid = register("run", dict(datasetId=did, rawPath="raw.json", status="COMPLETE", repetition=1,
                budgetMode="FIXED_BUDGET", budget={"tokens": 1000}, configuration=dict(variant="A",
                modelProfile="m", promptRevision="p", skillRevision="s", segmentation="whole",
                contextPolicy="c", passPolicy="p", retryPolicy="r", harnessRevision="h")))
            aid = register("alignment", dict(datasetId=did, runId=rid, groups=[
                dict(goldIds=["g"], predictionIds=["p"], verdict="FULL", evidence=["e"])]))
            report = call("eval-score", alignmentId=aid)["report"]
            self.assertEqual(report["metrics"]["EVAL-001"]["value"], 1)
            (root / "raw.json").write_text("{}", encoding="utf8")
            with self.assertRaises(ValueError):
                call("eval-score", alignmentId=aid)

    def test_structural_denominator_and_conflicting_verdict(self):
        gold = dict(atoms=[dict(id="g", features={"action": "hold"})],
                    obligations={"structural": [{"id": "o1"}, {"id": "o2"}, {"id": "o3"}]})
        run = dict(predictions=[dict(id="p", features={"action": "hold"}, evidence=["e"])])
        group = dict(goldIds=["g"], predictionIds=["p"], verdict="FULL", evidence=["e"])
        result = ev.score(gold, run, dict(groups=[group], judgments={"structural": {"o1": "YES", "o2": "NO"}}))
        metric = result["metrics"]["EVAL-030"]
        self.assertEqual((metric["numerator"], metric["denominator"], metric["unresolvedCount"]), (1, 3, 1))
        group["fieldVerdicts"] = {"action": "INCORRECT"}
        with self.assertRaises(ValueError):
            ev.score(gold, run, dict(groups=[group]))


if __name__ == "__main__":
    unittest.main()
