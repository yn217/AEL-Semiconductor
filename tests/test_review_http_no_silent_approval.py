"""#65 / PRD-014 (AT-012/018/027): over real HTTP a link change is only ever approved by an explicit, confirmed, snapshot-bound
review request; a proposal stays a draft candidate, a stale snapshot is refused without writing, and history is kept."""
import hashlib
import json
import shutil
import sys
import tempfile
import time
import unittest
from copy import deepcopy
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ai_policy_gate
import model_loader
import reviews
import serve
from task_router import ProviderSpec

TARGET = "TR-RTL-003-B"


def tree(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*.json"))}


def ready_policy():
    policy = {"policyId": "POL-LOCAL-FIXTURE", "forbidden": {}, "obligations": [], "requiredObligationIds": [],
              "noRequiredChecks": True, "approved": True, "approvedBy": "fixture-reviewer"}
    policy["policyDigest"] = ai_policy_gate.policy_digest(policy)
    return policy


class CheckpointProvider:
    provider_id = "MODEL-B"
    model_id = "Local-Checkpoint-Fixture"
    is_local = True
    ai_policy = ready_policy()

    def generate(self, task, assignment):
        ref, payload = assignment.contexts[0]
        lines = payload.decode("utf8").splitlines()
        line = next((i for i, value in enumerate(lines) if value.strip() and len(value) < 1000), 0)
        quote = lines[line]
        return {"taskId": task.task_id, "snapshotId": task.snapshot_id, "profileId": task.profile_id,
                "templateVersion": "local-checkpoint-test-v1", "generatedAt": "2026-12-16T10:00:00Z", "unresolved": [],
                "proposals": [{"checkpointId": "CP-01", "relation": "observed_by", "targetArtifactId": "ART-SVA",
                               "rangeId": ref.range_id,
                               "span": {"startLine": ref.start_line + line, "startColumn": 1,
                                        "endLine": ref.start_line + line, "endColumn": len(quote) + 1},
                               "quote": quote, "role": "assertion", "rationale": "Assertion observes ordered response.",
                               "limitations": ["No formal run executed."]}]}


class Harness:
    providers = ()
    adapters = {}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = shutil.copytree(ROOT / "examples" / "sync_fifo", Path(tmp.name) / "fixture",
                                       ignore=shutil.ignore_patterns(".sael-cache"))
        self.state = serve.State(SimpleNamespace(project=self.project, profile=None, server_port=8765,
                                                 task_providers=self.providers, task_adapters=self.adapters,
                                                 external_send_enabled=False))
        self.state.publish(model_loader.load(self.project))

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.project, self.httpd.state = self.project, self.state
        thread = Thread(target=self.httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"

    def model(self):
        return self.state.versions[0]

    def review_state(self):
        model = self.model()
        return reviews.describe(model, model.records[TARGET])

    def body(self, **changes):
        model, state = self.model(), self.review_state()
        return dict(profileId=model.profile, expectedSnapshotId=model.snapshot_id, targetId=TARGET,
                    targetDigest=state["targetDigest"], decision="approved", reason="Check both guard and pointer update", **changes)

    def post(self, path, body, *, confirm=True, session=True):
        headers = {"Content-Type": "application/json", "Origin": self.url}
        if confirm:
            headers["X-SAEL-Confirm"] = "yes"
        if session:
            headers["X-SAEL-Session"] = self.state.token
        request = Request(self.url + path, data=json.dumps(body).encode(), method="POST", headers=headers)
        try:
            with urlopen(request, timeout=30) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read() or b"{}")


class NoSilentApproval(Harness, unittest.TestCase):

    def test_an_approval_needs_the_explicit_confirmation_and_the_session_and_writes_nothing_otherwise(self):
        self.assertEqual(self.review_state()["reviewState"], "proposed")
        before = tree(self.project)
        body = self.body()
        status, _ = self.post("/api/v1/reviews", body, confirm=False)
        self.assertEqual(status, 403)
        status, _ = self.post("/api/v1/reviews", body, session=False)
        self.assertIn(status, (401, 403))
        self.assertEqual(tree(self.project), before)                                    # nothing was written
        self.assertEqual(self.review_state()["reviewState"], "proposed")

    def test_a_stale_snapshot_is_refused_and_the_earlier_review_stays_intact(self):
        stale = self.body()
        status, first = self.post("/api/v1/reviews", stale)
        self.assertEqual(status, 200, first)
        self.assertEqual(self.review_state()["reviewState"], "approved")
        after_first = tree(self.project)
        review_files = [key for key in after_first if "/reviews/" in key]
        self.assertTrue(review_files)
        status, _ = self.post("/api/v1/reviews", dict(stale, decision="rejected"))    # the snapshot moved on with the first write
        self.assertEqual(status, 409)
        self.assertEqual(tree(self.project), after_first)                               # refused without a write
        self.assertEqual(self.review_state()["reviewState"], "approved")
        fresh = self.body()
        status, second = self.post("/api/v1/reviews", dict(fresh, decision="rejected"))
        self.assertEqual(status, 200, second)
        now = tree(self.project)
        for key in review_files:
            self.assertEqual(now[key], after_first[key])                                # history is appended, never rewritten
        self.assertEqual(len([key for key in now if "/reviews/" in key]), len(review_files) + 1)
        self.assertEqual(self.model().records[second["data"]["recordId"]]["previousReviewId"], first["data"]["recordId"])

    def test_a_proposal_is_only_a_draft_candidate_and_never_an_approval(self):
        model = self.model()
        draft = deepcopy(model.records[TARGET])
        draft["id"] = "TR-CANDIDATE"
        anchors = []
        for i, ref in enumerate(draft["anchors"]):
            anchor = dict(model.records[ref["anchorId"]], id=f"ANC-CAND-{i}")
            ref["anchorId"] = anchor["id"]
            anchors.append(anchor)
        draft["extensions"] = {"newAnchors": anchors}
        status, reply = self.post("/api/v1/proposals", dict(profileId=model.profile, expectedSnapshotId=model.snapshot_id, record=draft))
        self.assertEqual(status, 200, reply)
        updated = self.model()
        self.assertEqual(updated.records["TR-CANDIDATE"]["lifecycle"], "draft")
        self.assertEqual(reviews.describe(updated, updated.records["TR-CANDIDATE"])["reviewState"], "proposed")
        self.assertFalse(any(r.get("targetId") == "TR-CANDIDATE" for r in updated.by_kind["Review"]))   # no review exists for it
        self.assertEqual(self.review_state()["reviewState"], "proposed")                # and the existing link is untouched

    def test_an_ai_origin_candidate_stays_draft_and_is_approved_only_by_an_explicit_review(self):
        model = self.model()
        draft = deepcopy(model.records[TARGET])
        draft.update(id="TR-AI-CANDIDATE", origin="ai", proposalMetadata=dict(
            model="test-model", templateVersion="1", generatedAt="2026-12-22T00:00:00Z", inputDigest="a" * 64, searchedArtifacts=[]))
        anchors = []
        for i, ref in enumerate(draft["anchors"]):
            anchor = dict(model.records[ref["anchorId"]], id=f"ANC-AI-{i}")
            ref["anchorId"] = anchor["id"]
            anchors.append(anchor)
        draft["extensions"] = {"newAnchors": anchors}
        status, reply = self.post("/api/v1/proposals", dict(profileId=model.profile, expectedSnapshotId=model.snapshot_id, record=draft))
        self.assertEqual(status, 200, reply)
        key = "TR-AI-CANDIDATE"
        updated = self.model()
        self.assertEqual(updated.records[key]["origin"], "ai")
        self.assertEqual(updated.records[key]["lifecycle"], "draft")
        self.assertEqual(reviews.describe(updated, updated.records[key])["reviewState"], "proposed")
        self.assertFalse(any(r.get("targetId") == key for r in updated.by_kind["Review"]))
        before = tree(self.project)
        digest = reviews.describe(updated, updated.records[key])["targetDigest"]
        body = dict(profileId=updated.profile, expectedSnapshotId=updated.snapshot_id, targetId=key,
                    targetDigest=digest, decision="approved", reason="Reviewed the AI candidate")
        self.assertEqual(self.post("/api/v1/reviews", body, confirm=False)[0], 403)
        self.assertEqual(tree(self.project), before)
        status, reply = self.post("/api/v1/reviews", body)
        self.assertEqual(status, 200, reply)
        record = self.model().records[reply["data"]["recordId"]]
        self.assertEqual((record["targetId"], record["decision"]), (key, "approved"))
        self.assertEqual(self.model().records[key]["origin"], "ai")

    def test_rtl_change_after_approval_blocks_stale_requests_and_a_fresh_review_keeps_the_old_history(self):
        status, first = self.post("/api/v1/reviews", self.body())
        self.assertEqual(status, 200, first)
        old = self.body()
        rtl = self.project / "rtl/sync_fifo.sv"
        original = rtl.read_bytes()
        changed = original.replace(b"else if (wr_accept)", b"else if (!wr_accept)")
        self.assertNotEqual(original, changed)
        rtl.write_bytes(changed)
        self.state.publish(model_loader.load(self.project))
        self.assertEqual(self.review_state()["reviewState"], "stale")
        self.assertFalse(self.review_state()["canApprove"])
        before = tree(self.project)
        status, _ = self.post("/api/v1/reviews", old)                      # request built before the RTL change
        self.assertEqual(status, 409)
        status, _ = self.post("/api/v1/reviews", self.body())              # fresh snapshot, but anchors no longer resolve
        self.assertGreaterEqual(status, 400)
        self.assertEqual(tree(self.project), before)
        self.assertEqual(self.model().records[first["data"]["recordId"]]["decision"], "approved")
        rtl.write_bytes(original)                                         # restore the reviewed RTL and re-review
        self.state.publish(model_loader.load(self.project))
        status, second = self.post("/api/v1/reviews", dict(self.body(), decision="rejected"))
        self.assertEqual(status, 200, second)
        record = self.model().records[second["data"]["recordId"]]
        self.assertEqual(record["previousReviewId"], first["data"]["recordId"])
        self.assertEqual(self.review_state()["reviewState"], "rejected")

    def test_two_approvals_from_the_same_snapshot_admit_exactly_one(self):
        body = self.body()
        results = []
        threads = [Thread(target=lambda: results.append(self.post("/api/v1/reviews", body)[0])) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(results), [200, 409])
        self.assertEqual(len([k for k in tree(self.project) if "/reviews/" in k]), 1)


class ProviderCandidateNoSilentApproval(Harness, unittest.TestCase):
    providers = (ProviderSpec("MODEL-B", CheckpointProvider.model_id, frozenset({"propose_checkpoint_links"}), 600_000,
                              frozenset({"internal"}), is_local=True),)
    adapters = {"MODEL-B": CheckpointProvider()}

    def test_a_provider_generated_candidate_is_saved_as_draft_and_is_never_approved_without_an_explicit_review(self):
        model = self.model()
        plan = self.state.plan_checkpoint_links({"snapshotId": model.snapshot_id, "patternId": "VP-FIFO-001-01",
                                                 "artifactId": "ART-SVA"})
        accepted = self.state.execute_checkpoint_links({"taskId": plan["taskId"], "snapshotId": plan["snapshotId"]})
        for _ in range(300):
            job = self.state.task_job(accepted["jobId"], plan["snapshotId"])
            if job["state"] in {"completed", "failed"}:
                break
            time.sleep(0.01)
        self.assertEqual(job["state"], "completed", job["diagnostics"])
        candidate_id = job["data"]["proposals"][0]["id"]
        self.assertNotIn(candidate_id, self.model().records)                          # a generated candidate is not yet stored
        save = dict(taskId=plan["taskId"], snapshotId=plan["snapshotId"], traceId=candidate_id)
        before = tree(self.project)
        self.assertEqual(self.post("/api/v1/tasks/checkpoints/save", dict(save, reason=" "))[0], 422)
        self.assertEqual(tree(self.project), before)                                    # a save needs a human reason
        status, reply = self.post("/api/v1/tasks/checkpoints/save", dict(save, reason="Quote matches the observed signal"))
        self.assertEqual(status, 200, reply)
        updated = self.model()
        self.assertEqual(updated.records[candidate_id]["lifecycle"], "draft")
        state = reviews.describe(updated, updated.records[candidate_id])
        self.assertEqual(state["reviewState"], "proposed")
        self.assertFalse(any(r.get("targetId") == candidate_id for r in updated.by_kind["Review"]))   # saving is not approving
        before = tree(self.project)
        body = dict(profileId=updated.profile, expectedSnapshotId=updated.snapshot_id, targetId=candidate_id,
                    targetDigest=state["targetDigest"], decision="approved", reason="Reviewed the provider candidate")
        self.assertEqual(self.post("/api/v1/reviews", body, confirm=False)[0], 403)
        self.assertEqual(tree(self.project), before)
        status, approved = self.post("/api/v1/reviews", body)
        self.assertEqual(status, 200, approved)
        record = self.model().records[approved["data"]["recordId"]]
        self.assertEqual((record["targetId"], record["decision"]), (candidate_id, "approved"))


if __name__ == "__main__":
    unittest.main()
