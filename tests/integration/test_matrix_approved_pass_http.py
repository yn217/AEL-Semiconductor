"""#64 / PRD-013 (AT-011/014/026): positive side of the matrix counts. Only when the requirement, pattern, implemented_by and
verified_by links are all approved AND the current run passes every checkpoint does an obligation count as evaluated/passed;
a later edit of the approved requirement drops it again. Expectations come from how the fixture was built."""
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import evidence
import model_loader
import reviews
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from integration.test_matrix_coverage_http import matrix_server

REQ, PATTERN = "REQ-FIFO-001", "VP-FIFO-001-01"
TARGETS = (REQ, PATTERN, "TR-RTL-001", "TR-VP-001-01-001")
OB = "OB-001-01-01"   # the only REQ-FIFO-001 obligation (OB-001-01-02 belongs to REQ-FIFO-008, left unapproved)


def approve(root, key):
    model = model_loader.load(root)
    state = reviews.describe(model, model.records[key])
    reviews.write(root, model, "/api/v1/reviews", dict(
        profileId=model.profile, expectedSnapshotId=model.snapshot_id, targetId=key,
        targetDigest=state["targetDigest"], decision="approved", reason="fixture"))


def run_with(root, directory, statuses):
    log = b"CP-01/CP-02 results: test fixture only\n"
    (root / "verif").mkdir(exist_ok=True)
    (root / "verif" / "pos.log").write_bytes(log)
    artifact = dict(schemaVersion=1, kind="Artifact", id="ART-POS-LOG", title="Positive fixture log", revision=1, lifecycle="draft",
                    owner="fixture", artifactKind="log", path="verif/pos.log", contentHash=hashlib.sha256(log).hexdigest(),
                    profiles=["default"])
    (root / ".sael" / "artifacts" / "ART-POS-LOG.json").write_text(json.dumps(artifact), encoding="utf-8")
    model = model_loader.load(root)
    results = [dict(patternId=PATTERN, checkpointId=cp, artifactId="ART-POS-LOG", reason="fixture", status=s)
               for cp, s in zip(("CP-01", "CP-02"), statuses)]
    run = dict(kind="EvidenceRun", schemaVersion=1, id="EV-POS", revision=1, runId="run-pos", title="Pos", owner="fixture",
               lifecycle="draft", profileId="default", tool=dict(name="fixture", version="1.0"), seed=1,
               startedAt="2026-01-01T00:00:00Z", endedAt="2026-01-01T00:01:00Z", provenance="imported", artifacts=["ART-POS-LOG"],
               results=results, inputs=dict(evidence.input_digests(model), commandDigest="0" * 64))
    manifest = Path(directory) / "manifest.json"
    manifest.write_text(json.dumps(run), encoding="utf-8")
    evidence.import_manifest(model, manifest, False)


class ApprovedPass(unittest.TestCase):
    def project(self, directory, statuses):
        root = shutil.copytree(ROOT / "examples" / "sync_fifo", Path(directory) / "p", ignore=shutil.ignore_patterns(".sael-cache"))
        for key in TARGETS:
            approve(root, key)
        run_with(root, directory, statuses)
        return root

    def counts(self, root):
        model = model_loader.load(root)
        self.assertFalse(model.fatal)
        with matrix_server(model) as get:
            return get("matrix-coverage")["summary"]["counts"], {r["ob"]["id"]: r for r in get("matrix")["items"] if r["ob"]}

    def test_approved_links_and_current_pass_count_as_passed(self):
        with tempfile.TemporaryDirectory() as directory:
            counts, rows = self.counts(self.project(directory, ("pass", "pass")))
            self.assertEqual((counts["evaluated"], counts["passed"]), (1, 1))
            self.assertIn("current PASS", rows[OB]["observations"])
            self.assertNotIn("パターン未リンク", rows[OB]["flags"])
            self.assertIn("パターン未リンク", rows["OB-001-01-02"]["flags"])

    def test_one_fail_is_evaluated_but_not_passed(self):
        with tempfile.TemporaryDirectory() as directory:
            counts, _ = self.counts(self.project(directory, ("fail", "pass")))
            self.assertEqual((counts["evaluated"], counts["passed"]), (1, 0))

    def test_not_run_is_neither_evaluated_nor_passed(self):
        with tempfile.TemporaryDirectory() as directory:
            counts, _ = self.counts(self.project(directory, ("not_run", "pass")))
            self.assertEqual((counts["evaluated"], counts["passed"]), (0, 0))

    def test_editing_approved_requirement_withdraws_the_pass(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self.project(directory, ("pass", "pass"))
            path, = (root / ".sael").rglob(REQ + ".json")
            record = json.loads(path.read_text(encoding="utf-8"))
            record["title"] += " (revised)"
            path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
            counts, _ = self.counts(root)
            self.assertEqual((counts["evaluated"], counts["passed"]), (0, 0))


if __name__ == "__main__":
    unittest.main()
