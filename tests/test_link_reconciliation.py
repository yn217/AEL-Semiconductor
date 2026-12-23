"""PRD-003: many-to-many link reconciliation over the real sync_fifo project."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import evidence
import link_reconciliation
import model_loader

FIFO = ROOT / "examples/sync_fifo"


def project_copy(tmp):
    return shutil.copytree(FIFO, Path(tmp) / "p", ignore=shutil.ignore_patterns(".sael-cache", "__pycache__"))


def expected_counts():
    """Independent count straight from the trace JSON files."""
    traces = [json.loads(p.read_text("utf8")) for p in (FIFO / ".sael/traces").glob("*.json")]
    req = {t["from"]["id"] for t in traces if t["relation"] == "verified_by"}
    patterns = {t["to"]["id"] for t in traces if t["relation"] == "verified_by"}
    sva = {(r, t["id"]) for t in traces if t["relation"] == "observed_by" and t["to"]["id"] == "ART-SVA"
           for r in {v["from"]["id"] for v in traces if v["relation"] == "verified_by" and v["to"]["id"] == t["from"]["id"]}}
    return req, patterns, sva


class ReconcileTest(unittest.TestCase):
    def test_counts_and_reverse_match_records(self):
        model = model_loader.load(FIFO)
        report = link_reconciliation.reconcile(model)
        self.assertTrue(report["consistent"], report["problems"])
        self.assertEqual(report["forward"], report["reverse"])
        req, patterns, sva = expected_counts()
        self.assertEqual(report["distinctTargets"]["pattern"], len(patterns))
        self.assertEqual(report["counts"]["sva"], len(sva))
        self.assertEqual(report["distinctTargets"]["sva"], 1)
        self.assertEqual(report["distinctTargets"]["rtl"], 1)
        self.assertEqual(report["distinctTargets"]["spec"], 1)
        self.assertEqual({r for r, _ in sva}, set(report["reverseOf"]["ART-SVA|sva"]))
        self.assertEqual(report["distinctTargets"]["coverage"], 0)
        self.assertEqual(report["counts"]["result"], 0)
        self.assertIn("ART-SVA", report["manyToMany"]["targetsWithMultipleRequirements"])
        self.assertTrue(report["manyToMany"]["requirementsWithMultipleTargets"])

    def test_removed_anchor_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = project_copy(tmp)
            (root / ".sael/anchors/ANC-SVA-A-FULL-REJECT.json").unlink()
            report = link_reconciliation.reconcile(model_loader.load(root))
            self.assertFalse(report["consistent"])
            self.assertTrue(report["problems"])

    def test_removed_trace_drops_count(self):
        base = link_reconciliation.reconcile(model_loader.load(FIFO))
        with tempfile.TemporaryDirectory() as tmp:
            root = project_copy(tmp)
            (root / ".sael/traces/TR-RTL-003-A.json").unlink()
            report = link_reconciliation.reconcile(model_loader.load(root))
            self.assertEqual(report["counts"]["rtl"], base["counts"]["rtl"] - 1)


class ResultAndCoverageLinkTest(unittest.TestCase):
    """Fixture with a real imported EvidenceRun and coverage artifact; expectations come from raw JSON."""
    REQS = ("REQ-FIFO-003-A", "REQ-FIFO-003-B")

    def build(self, cov_hash=None, req_ids=REQS):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = project_copy(tmp.name)
        log, cov = b"CP-01: fixture log\n", b"bins 3/4\n"
        (self.root / "verif/result.log").write_bytes(log)
        (self.root / "verif/coverage.txt").write_bytes(cov)
        self.cov_sha = hashlib.sha256(cov).hexdigest()
        for aid, kind, path, data in (("ART-LOG", "log", "verif/result.log", log), ("ART-COV", "coverage", "verif/coverage.txt", cov)):
            (self.root / ".sael/artifacts" / (aid + ".json")).write_text(json.dumps(dict(
                schemaVersion=1, kind="Artifact", id=aid, title=aid, revision=1, lifecycle="draft", owner="fixture",
                artifactKind=kind, path=path, contentHash=hashlib.sha256(data).hexdigest(), profiles=["default"])), "utf8")
        model = model_loader.load(self.root)
        manifest = self.tmp / "run.json"
        manifest.write_text(json.dumps(dict(
            kind="EvidenceRun", schemaVersion=1, id="EV-R1", revision=1, runId="R1", title="Fixture", owner="fixture",
            lifecycle="draft", profileId="default", tool=dict(name="fixture-sim", version="1"), seed=1,
            startedAt="2026-01-01T00:00:00Z", endedAt="2026-01-01T00:01:00Z", provenance="imported",
            artifacts=["ART-LOG", "ART-COV"],
            results=[dict(patternId="VP-FIFO-003-01", checkpointId="CP-01", artifactId="ART-LOG", reason="fixture", status="pass")],
            coverageMeasurements=[dict(id="COV-" + q, requirementId=q, artifactId="ART-COV", contentHash=self.cov_sha,
                                       metric="bins", covered=3, total=4) for q in req_ids],
            inputs=dict(evidence.input_digests(model), commandDigest="0" * 64))), "utf8")
        evidence.import_manifest(model, manifest, False)
        return model_loader.load(self.root)

    def raw(self, folder):
        return [json.loads(p.read_text("utf8")) for p in (self.root / ".sael" / folder).glob("*.json")]

    def test_result_and_coverage_links_match_raw_records(self):
        report = link_reconciliation.reconcile(self.build())
        self.assertTrue(report["consistent"], report["problems"])
        traces = self.raw("traces")
        run = next(r for r in self.raw("evidence") if r["id"] == "EV-R1")
        verifiers = {t["from"]["id"] for t in traces if t["relation"] == "verified_by" and t["to"]["id"] == "VP-FIFO-003-01"}
        self.assertTrue(set(self.REQS) <= verifiers)
        self.assertEqual(report["distinctTargets"]["result"], 1)
        self.assertEqual(report["counts"]["result"], len(verifiers))
        self.assertEqual(report["distinctTargets"]["coverage"], 1)
        self.assertEqual(report["counts"]["coverage"], len(run["coverageMeasurements"]))
        self.assertEqual(set(report["reverseOf"]["ART-COV|coverage"]), set(self.REQS))
        self.assertEqual(set(report["reverseOf"]["EV-R1|result"]), verifiers)
        self.assertIn("ART-COV", report["manyToMany"]["targetsWithMultipleRequirements"])
        self.assertIn("EV-R1", report["manyToMany"]["targetsWithMultipleRequirements"])

    def test_coverage_version_mismatch_is_reported(self):
        self.build()
        path = self.root / ".sael/artifacts/ART-COV.json"
        data = json.loads(path.read_text("utf8"))
        data["contentHash"] = "f" * 64
        path.write_text(json.dumps(data), "utf8")
        report = link_reconciliation.reconcile(model_loader.load(self.root))
        self.assertFalse(report["consistent"])
        self.assertIn("VERSION-MISMATCH", {p["code"] for p in report["problems"]})

    def test_coverage_for_unknown_requirement_is_rejected_at_import(self):
        with self.assertRaisesRegex(ValueError, "Invalid coverage measurement"):
            self.build(req_ids=("REQ-NOPE",))

    def test_coverage_requirement_removed_after_import_is_reported(self):
        self.build()
        (self.root / ".sael/requirements/REQ-FIFO-003-B.json").unlink()
        report = link_reconciliation.reconcile(model_loader.load(self.root))
        self.assertFalse(report["consistent"])
        self.assertIn("TARGET-MISSING", {p["code"] for p in report["problems"]})

    def test_removed_verified_by_trace_drops_result_links(self):
        base = link_reconciliation.reconcile(self.build())
        trace = next(t for t in self.raw("traces")
                     if t["relation"] == "verified_by" and t["to"]["id"] == "VP-FIFO-003-01" and t["from"]["id"] == self.REQS[0])
        (self.root / ".sael/traces" / (trace["id"] + ".json")).unlink()
        report = link_reconciliation.reconcile(model_loader.load(self.root))
        self.assertEqual(report["counts"]["result"], base["counts"]["result"] - 1)
        self.assertNotIn(self.REQS[0], report["reverseOf"].get("EV-R1|result", []))


if __name__ == "__main__":
    unittest.main()
