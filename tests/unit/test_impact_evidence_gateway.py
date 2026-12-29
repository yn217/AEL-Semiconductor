"""Focused HTTP contract for the historical evidence review gateway."""
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import evidence
import impact_evidence_reuse as reuse
import serve


def model(root, snapshot):
    records = {
        "REQ": dict(id="REQ", kind="Requirement", applicability=dict(profiles=["p"]), text="empty"),
        "OB": dict(id="OB", kind="VerificationObligation", profileId="p", requirementId="REQ"),
        "PAT": dict(id="PAT", kind="VerificationPattern", profiles=["p"],
                    expected=[dict(id="CP", obligationRefs=["OB"])]),
        "LOG": dict(id="LOG", kind="Artifact", artifactKind="log", profiles=["p"]),
        "CMD": dict(id="CMD", kind="Artifact", artifactKind="log", profiles=["p"]),
        "RUN": dict(id="RUN", kind="EvidenceRun", runId="R", profileId="p", provenance="imported",
                    artifacts=["LOG", "CMD"], commandArtifactId="CMD",
                    results=[dict(patternId="PAT", checkpointId="CP", status="pass", artifactId="LOG")]),
    }
    m = SimpleNamespace(root=root, snapshot_id=snapshot, profile="p", fatal=False, profiles={"p": dict(id="p")},
                        config=dict(projectId="P"), records=records, stale=set(),
                        sources={k: SimpleNamespace(hash=k.lower() * 32) for k in ("LOG", "CMD")},
                        runs={"RUN": "current"}, command_checks={"RUN": "matched"})
    records["RUN"]["inputs"] = dict(evidence.input_digests(m), commandDigest="c" * 64)
    return m


class ImpactEvidenceGateway(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.old, self.new = model(self.root, "old"), model(self.root, "new")
        self.state = SimpleNamespace(token="test-token", versions=[self.new, self.old], project=self.root,
                                     profile="p", lock=threading.RLock())
        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass
        self.server = serve.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.state = self.state
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join, 3)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.path = "/api/v1/impact-evidence-review"

    def call(self, path, body=None, headers=None):
        h = {"X-SAEL-Session": "test-token", "Origin": self.base}
        if body is not None:
            h.update({"Content-Type": "application/json", "X-SAEL-Confirm": "yes"})
        if headers is not None:
            h.update(headers)
        req = Request(self.base + path, None if body is None else json.dumps(body).encode(), headers=h)
        try:
            with urlopen(req, timeout=10) as response:
                return response.status, json.load(response)
        except HTTPError as exc:
            with exc:
                return exc.code, json.load(exc)

    def query(self, **values):
        p = dict(snapshot="new", baseline="old", run="RUN")
        p.update(values)
        return self.path + "?" + "&".join(f"{k}={v}" for k, v in p.items())

    def test_read_requires_session_and_two_retained_versions(self):
        self.assertEqual(self.call(self.query(), headers={"X-SAEL-Session": ""})[0], 401)
        status, data = self.call(self.query())
        self.assertEqual(status, 200)
        self.assertEqual(data["data"]["applicability"], "REUSE_CANDIDATE")
        self.assertEqual(self.call(self.query(baseline="new"))[0], 409)
        self.assertEqual(self.call(self.query(baseline="missing"))[0], 409)
        self.assertEqual(self.call(self.query(run="../bad"))[0], 400)
        self.assertIn(self.call(self.query() + "&extra=1")[0], (400, 422))

    def test_read_bounds_large_dependency_and_result_previews(self):
        data = reuse.assess(self.old, self.new, "RUN")
        large = {f"R{i}": {"recordDigest": str(i)} for i in range(120)}
        data["binding"]["dependencySet"].update(records=large, evidenceArtifacts=large)
        data["binding"]["scope"]["checkpoints"] = [["P", str(i)] for i in range(120)]
        data["recordedResults"] = [{"checkpointId": str(i)} for i in range(120)]
        with patch("impact_evidence_reuse.read_review", return_value=data):
            status, body = self.call(self.query())
        self.assertEqual(status, 200)
        d = body["data"]
        self.assertEqual(d["bindingDigest"], data["bindingDigest"])
        self.assertEqual(d["binding"]["scope"]["checkpointCount"], 120)
        self.assertEqual(len(d["binding"]["scope"]["checkpoints"]), 20)
        self.assertEqual(d["binding"]["dependencySet"]["recordCount"], 120)
        self.assertEqual(len(d["binding"]["dependencySet"]["records"]), 20)
        self.assertEqual(d["binding"]["dependencySet"]["evidenceArtifactCount"], 120)
        self.assertEqual(len(d["binding"]["dependencySet"]["evidenceArtifacts"]), 20)
        self.assertEqual((d["recordedResultsCount"], len(d["recordedResults"])), (120, 20))

    def test_page_is_bound_to_current_review(self):
        _, body = self.call(self.query())
        digest = body["data"]["bindingDigest"]
        status, page = self.call(self.query(binding=digest, section="records", offset=0))
        self.assertEqual(status, 200)
        self.assertEqual(page["data"]["bindingDigest"], digest)
        self.assertTrue(page["data"]["items"])
        self.assertEqual(self.call(self.query(binding="0" * 64, section="records", offset=0))[0], 409)
        self.assertEqual(self.call(self.query(binding=digest, section="records", offset="-1"))[0], 400)

    def test_write_confirmation_cas_idempotency_and_snapshot_conflict(self):
        _, result = self.call(self.query())
        body = dict(snapshot="new", baseline="old", run="RUN", expectedDigest=result["data"]["bindingDigest"],
                    expectedVersion=0, requestId="first", actor="reviewer", decision="approved", reason="checked",
                    basis={k: "reviewed " + k for k in reuse.BASIS_FIELDS}, inputChangeBasis={},
                    dependencyComplete=True, unresolvedScope=[], frontier=[])
        self.assertEqual(self.call(self.path, body, {"X-SAEL-Confirm": ""})[0], 403)
        self.assertEqual(self.call(self.path, body, {"X-SAEL-Session": ""})[0], 401)
        with patch("model_loader.load", return_value=self.new):
            status, saved = self.call(self.path, body)
            self.assertEqual(status, 200)
            self.assertEqual(saved["data"]["version"], 1)
            self.assertFalse(saved["data"]["identityVerified"])
            self.assertEqual(self.call(self.path, body)[1]["data"], saved["data"])
            changed = dict(body, requestId="second")
            self.assertEqual(self.call(self.path, changed)[0], 409)
            self.assertEqual(self.call(self.path, dict(body, snapshot="old"))[0], 409)
            self.assertEqual(self.call(self.path, dict(body, baseline="missing"))[0], 409)
        status, result = self.call(self.query())
        self.assertEqual(status, 200)
        self.assertEqual(result["data"]["applicability"], "REUSED_APPROVED")
        self.assertFalse(result["data"]["currentPass"])


if __name__ == "__main__":
    unittest.main()
