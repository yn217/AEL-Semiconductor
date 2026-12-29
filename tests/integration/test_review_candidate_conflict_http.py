"""AT-012/AT-018: an AI candidate is not counted, and a stale write gets 409 without overwriting.

The FIFO fixture is copied to a temporary directory. REQ-FIFO-006, VP-FIFO-006-01 and the
verified_by trace between them are approved first, so the only missing piece for the
implementation count of REQ-FIFO-006 is an approved implemented_by trace. Everything after
that goes through the entries a user touches: ``sael.py serve`` (the Workbench API with its
session and confirmation headers) and ``sael.py coverage`` / ``sael.py check``.
"""
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import reviews

REQUIREMENT = "REQ-FIFO-006"
CANDIDATE = "TR-AI-006"
PRECONDITIONS = ("REQ-FIFO-006", "VP-FIFO-006-01", "TR-VP-006-01-006")


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class CandidateApprovalConflictTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.project = shutil.copytree(ROOT / "examples/sync_fifo", Path(cls.temp.name) / "fifo")
        cls.sidecar = cls.project / ".sael"
        cls.env = dict(os.environ, LOCALAPPDATA=str(Path(cls.temp.name) / "cache"),
                       PYTHONDONTWRITEBYTECODE="1")
        for target in PRECONDITIONS:
            model = model_loader.load(cls.project)
            state = reviews.describe(model, model.records[target])
            reviews.write(cls.project, model, "/api/v1/reviews", dict(
                expectedSnapshotId=model.snapshot_id, profileId=model.profile, targetId=target,
                targetDigest=state["targetDigest"], decision="approved", reason="Fixture precondition"))
        port = free_port()
        cls.base = f"http://127.0.0.1:{port}"
        cls.server = subprocess.Popen(
            [sys.executable, str(ROOT / "sael.py"), "--project", str(cls.project), "serve",
             "--port", str(port), "--no-open"],
            cwd=cls.temp.name, env=cls.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        line = cls.server.stdout.readline()
        if not line.startswith(cls.base + "/"):
            cls.server.kill()
            raise RuntimeError(line + cls.server.stderr.read())

    @classmethod
    def tearDownClass(cls):
        cls.server.terminate()
        cls.server.wait(timeout=30)
        cls.server.stdout.close()
        cls.server.stderr.close()
        cls.temp.cleanup()

    def snapshot(self):
        deadline = time.monotonic() + 120
        while True:
            with urlopen(self.base + "/api/snapshot", timeout=60) as response:
                data = json.loads(response.read())
            if "snapshotId" in data:
                return data, {row["id"]: row for row in data["records"]}
            self.assertEqual("running", data.get("state"), data)
            self.assertLess(time.monotonic(), deadline, "snapshot was not published")
            time.sleep(0.2)

    def post(self, path, body, token):
        request = Request(self.base + path, data=json.dumps(body).encode(), method="POST", headers={
            "Content-Type": "application/json", "X-SAEL-Session": token,
            "X-SAEL-Confirm": "yes", "Origin": self.base})
        try:
            with urlopen(request, timeout=120) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def matrix_counts(self, snapshot_id):
        with urlopen(f"{self.base}/api/browse/{snapshot_id}/matrix-coverage", timeout=60) as response:
            return json.loads(response.read())["summary"]["counts"]

    def cli(self, *args):
        result = subprocess.run(
            [sys.executable, str(ROOT / "sael.py"), "--project", str(self.project), "--format", "json", *args],
            cwd=self.temp.name, env=self.env, capture_output=True, text=True, timeout=300)
        return result.returncode, json.loads(result.stdout)

    def coverage_rows(self):
        code, result = self.cli("coverage")
        self.assertEqual(0, code)
        rows = [row for row in result["data"]["rows"] if row["requirementId"] == REQUIREMENT]
        self.assertTrue(rows)
        return rows

    def sidecar_files(self):
        return {str(path.relative_to(self.sidecar)): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in sorted(self.sidecar.rglob("*")) if path.is_file()}

    def review(self, snapshot, records, decision, **override):
        body = dict(expectedSnapshotId=snapshot["snapshotId"], profileId=snapshot["profileId"],
                    targetId=CANDIDATE, targetDigest=records[CANDIDATE]["targetDigest"],
                    decision=decision, reason="Checked guard and pointer wrap")
        body.update(override)
        return self.post("/api/v1/reviews", body, snapshot["session"])

    def test_candidate_is_not_counted_and_stale_writes_conflict(self):
        first, records = self.snapshot()
        self.assertEqual("approved", records[REQUIREMENT].get("reviewState", "approved"))
        before = self.matrix_counts(first["snapshotId"])
        self.assertEqual(2, before["plan"])
        self.assertEqual(0, before["implementation"])

        # An AI candidate for the missing implemented_by link, saved through the Workbench API.
        source = records["TR-RTL-006"]
        record = {key: source[key] for key in ("schemaVersion", "revision", "owner", "kind", "from",
                                               "relation", "to", "anchors", "role", "scope")}
        record.update(id=CANDIDATE, title=CANDIDATE, lifecycle="draft", origin="ai",
                      rationale="AI candidate: wrap and pointer update",
                      proposalMetadata=dict(model="fixture-model", templateVersion="fixture-v1",
                                            generatedAt="2026-12-18T00:00:00Z", inputDigest="0" * 64,
                                            searchedArtifacts=["ART-RTL"]))
        status, created = self.post("/api/v1/proposals", dict(
            expectedSnapshotId=first["snapshotId"], profileId=first["profileId"], record=record),
            first["session"])
        self.assertEqual(200, status, created)
        candidate, records = self.snapshot()
        self.assertEqual(created["data"]["newSnapshotId"], candidate["snapshotId"])
        self.assertEqual("proposed", records[CANDIDATE]["reviewState"])

        # Candidate only: not in the approved implementation count, in the API or the CLI.
        self.assertEqual(before, self.matrix_counts(candidate["snapshotId"]))
        for row in self.coverage_rows():
            self.assertTrue(row["plan"], row)
            self.assertFalse(row["implementation"], row)
            self.assertIn("implementation_unapproved_or_missing", row["reasons"])
        code, checked = self.cli("check")
        self.assertEqual(0, code)
        self.assertIn(("TRC-001", "Only candidates for implemented_by", False),
                      {(d["ruleId"], d["message"], d["blocking"]) for d in checked["diagnostics"]
                       if d["entityId"] == REQUIREMENT})

        # Stale snapshot, stale target digest, and overwriting the candidate: 409, nothing written.
        files = self.sidecar_files()
        for override in (dict(expectedSnapshotId=first["snapshotId"]), dict(targetDigest="0" * 64)):
            status, error = self.review(candidate, records, "approved", **override)
            self.assertEqual(409, status, (override, error))
        status, error = self.post("/api/v1/proposals", dict(
            expectedSnapshotId=candidate["snapshotId"], profileId=candidate["profileId"],
            record=dict(record, rationale="Replaced by a later candidate")), candidate["session"])
        self.assertEqual(409, status, error)
        self.assertEqual(files, self.sidecar_files())
        self.assertEqual(before, self.matrix_counts(self.snapshot()[0]["snapshotId"]))

        # Positive control: approving on the current snapshot is what makes it count.
        barrier = Barrier(2)

        def approve_concurrently():
            barrier.wait(timeout=10)
            return self.review(candidate, records, "approved")

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(approve_concurrently) for _ in range(2)]
            responses = [future.result(timeout=150) for future in futures]
        self.assertEqual([200, 409], sorted(status for status, _ in responses), responses)
        approved = next(body for status, body in responses if status == 200)
        review_id = approved["data"]["recordId"]
        current, current_records = self.snapshot()
        self.assertEqual(approved["data"]["newSnapshotId"], current["snapshotId"])
        self.assertEqual("approved", current_records[CANDIDATE]["reviewState"])
        self.assertEqual(dict(before, implementation=2), self.matrix_counts(current["snapshotId"]))
        for row in self.coverage_rows():
            self.assertTrue(row["implementation"], row)
            self.assertNotIn("implementation_unapproved_or_missing", row["reasons"])

        # A rejection prepared on the pre-approval snapshot must not replace the approval.
        files = self.sidecar_files()
        status, error = self.review(candidate, records, "rejected")
        self.assertEqual(409, status, error)
        self.assertEqual(files, self.sidecar_files())
        model = model_loader.load(self.project)
        state = reviews.describe(model, model.records[CANDIDATE])
        self.assertEqual(("approved", review_id), (state["reviewState"], state["previousReviewId"]))
        self.assertEqual(["approved"], [r["decision"] for r in model.by_kind["Review"]
                                        if r["targetId"] == CANDIDATE])
        self.assertEqual(dict(before, implementation=2), self.matrix_counts(self.snapshot()[0]["snapshotId"]))


if __name__ == "__main__":
    unittest.main()
