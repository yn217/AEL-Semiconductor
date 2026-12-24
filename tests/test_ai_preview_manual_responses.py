"""#115: real responses of ai-question-preview, ai-answer-preview and manual-requirements satisfy the documented schemas."""
import json
import shutil
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import serve

API = json.loads((ROOT / "contracts" / "api" / "openapi.json").read_text(encoding="utf8"))
QUESTION, ANSWER, MANUAL = ("/api/v1/ai-question-preview", "/api/v1/ai-answer-preview", "/api/v1/manual-requirements")


def validator(path):
    schema = API["paths"][path]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
    return Draft202012Validator(dict(schema, components=API["components"]))


class AiPreviewAndManualResponses(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        project = shutil.copytree(ROOT / "examples/sync_fifo", Path(self.tmp.name) / "fixture",
                                  ignore=shutil.ignore_patterns(".sael-cache"))
        self.state = serve.State(SimpleNamespace(project=project, profile=None, server_port=8765,
                                                 task_providers=(), task_adapters={}))
        self.model = self.state.publish(model_loader.load(project))

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.project, self.server.state = self.state.project, self.state
        thread = Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close(), thread.join(timeout=2)))
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def post(self, path, body):
        headers = {"X-SAEL-Session": self.state.token, "Content-Type": "application/json",
                   "Origin": self.base, "X-SAEL-Confirm": "yes"}
        request = Request(self.base + path, data=json.dumps(body).encode(), headers=headers, method="POST")
        try:
            with urlopen(request, timeout=20) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def scope(self):
        return {"snapshotId": self.model.snapshot_id, "profileId": self.model.profile,
                "requirementId": "REQ-FIFO-001", "targetRefs": []}

    def test_question_preview_with_citations(self):
        status, body = self.post(QUESTION, dict(self.scope(), question="受理条件を確認してください"))
        self.assertEqual(status, 200, body)
        self.assertEqual(list(validator(QUESTION).iter_errors(body)), [], body)
        self.assertTrue(body["citations"])                                            # populated citation items are validated
        self.assertEqual(body["provenance"], "local source anchors; review before sharing")

    def test_question_preview_with_selected_pattern_matches_contract(self):
        scope = dict(self.scope(), targetRefs=["TR-VP-001-01-001"], question="検証条件を確認")
        status, body = self.post(QUESTION, scope)
        self.assertEqual(status, 200, body)
        self.assertEqual(list(validator(QUESTION).iter_errors(body)), [])
        self.assertEqual(body["verificationPatterns"][0]["traceId"], scope["targetRefs"][0])

    def test_question_io_does_not_hold_state_lock_and_rejects_new_snapshot(self):
        import ai_answer_preview
        original = ai_answer_preview.question_bundle
        entered, release = Event(), Event()
        def slow_bundle(model, body):
            entered.set()
            if not release.wait(5):
                raise TimeoutError("test release")
            return original(model, body)
        previous = self.state.versions
        with patch.object(ai_answer_preview, "question_bundle", slow_bundle), ThreadPoolExecutor(1) as pool:
            future = pool.submit(self.post, QUESTION, dict(self.scope(), question="確認"))
            try:
                self.assertTrue(entered.wait(5))
                acquired = self.state.lock.acquire(timeout=2)
                self.assertTrue(acquired, "source IO held the state lock")
                try:
                    self.state.versions = (SimpleNamespace(snapshot_id="new-snapshot"),)
                finally:
                    self.state.lock.release()
                release.set()
                status, _ = future.result(timeout=5)
                self.assertEqual(status, 409)
            finally:
                release.set()
                with self.state.lock:
                    self.state.versions = previous

    def test_answer_preview_with_a_quoted_finding_stays_candidate_review(self):
        status, question = self.post(QUESTION, dict(self.scope(), question="x"))
        cite = question["citations"][0]
        answer = dict(self.scope(), modelLabel="手動確認", verdict="insufficient", summary="根拠が不足している",
                      findings=[{"anchorId": cite["anchorId"], "quote": cite["quote"], "category": "ambiguity",
                                 "severity": "low", "issue": "条件が曖昧", "impact": "検証できない"}],
                      limitations=["原文のみを確認した"])
        status, body = self.post(ANSWER, answer)
        self.assertEqual(status, 200, body)
        self.assertEqual(list(validator(ANSWER).iter_errors(body)), [], body)
        self.assertEqual(body["status"], "candidate_review")
        self.assertEqual(len(body["findings"]), 1)
        self.assertTrue(body["modelId"].endswith("（自己申告）"))                        # a self-declared label, not a verified model

    def test_manual_requirement_returns_the_new_record_and_snapshot(self):
        source = self.model.sources["ART-SPEC"]
        requirement = self.model.records["REQ-FIFO-001"]
        body = {"expectedSnapshotId": self.model.snapshot_id, "profileId": self.model.profile, "artifactId": "ART-SPEC",
                "contentHash": source.hash, "span": {"startLine": 31, "startColumn": 1, "endLine": 31, "endColumn": 20},
                "id": "REQ-MANUAL-001", "title": "手動追加", "statement": "手動で追加した要求", "scope": "leaf",
                "parent": None, "condition": "always", "acceptance": requirement["acceptance"], "reason": "原文で確認した"}
        status, response = self.post(MANUAL, body)
        self.assertEqual(status, 200, response)
        self.assertEqual(list(validator(MANUAL).iter_errors(response)), [], response)
        self.assertEqual(response["data"]["recordId"], "REQ-MANUAL-001")
        self.assertNotEqual(response["data"]["newSnapshotId"], self.model.snapshot_id)
        self.assertEqual(self.state.versions[0].records["REQ-MANUAL-001"]["lifecycle"], "draft")

    def test_schemas_reject_wrong_shapes(self):
        status, question = self.post(QUESTION, dict(self.scope(), question="x"))
        bad_citation = dict(question["citations"][0], span={"startLine": "1"})
        check = validator(QUESTION)
        for bad in ({**question, "citations": [bad_citation]}, {k: v for k, v in question.items() if k != "provenance"}):
            self.assertTrue(list(check.iter_errors(bad)), bad)
        answer = {"snapshotId": "s", "profileId": "p", "requirementId": "R", "targetRefs": [], "targetId": "R",
                  "inputDigest": "0" * 64, "modelId": "m", "verdict": "supported", "summary": "s", "findings": [],
                  "limitations": [], "status": "candidate_review"}
        check = validator(ANSWER)
        self.assertEqual(list(check.iter_errors(answer)), [])
        for bad in ({**answer, "status": "approved"}, {**answer, "verdict": "maybe"}, {**answer, "inputDigest": "xyz"}):
            self.assertTrue(list(check.iter_errors(bad)), bad)
        check = validator(MANUAL)
        good = {"snapshotId": "s", "profileId": "p", "data": {"recordId": "R", "newSnapshotId": "n"}, "diagnostics": [], "nextCursor": None}
        self.assertEqual(list(check.iter_errors(good)), [])
        self.assertTrue(list(check.iter_errors({**good, "data": {"recordId": "R"}})))


if __name__ == "__main__":
    unittest.main()
