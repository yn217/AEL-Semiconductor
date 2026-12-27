"""Acceptance tests for docs/87 section 5 and 7.4 (AI-87-01..04, PROV-D01..D07).

Expected values come from docs/87 and tests/contracts/ai-harness-cases.json, not from
implementation output. Items the implementation does not yet satisfy fail on purpose.
"""
import io
import json
import logging
import os
import sys
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import provider_prompt as pp
import task_router
from ai_provider_adapter import Policy, check_send, log_record, sanitize_request
from providers import ModelRequest, ResponsesAdapter
from provider_test_policy import work_policy, send_policy
from task_router import ContextSlice, ProviderSpec, TaskRequest, TaskRouter

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
REMOTE = {"providerId": "P1", "locality": "remote"}
LOCAL = {"providerId": "L1", "locality": "local"}
MANIFEST = [{"artifactId": "ART-A", "classification": "internal"}]
CASES = {c["id"]: c for c in json.loads(
    (ROOT / "tests/contracts/ai-harness-cases.json").read_text(encoding="utf-8"))["cases"]}


def policy(**kw):
    base = dict(id="POL", allowedProviderIds=frozenset({"P1", "L1"}), allowedArtifactIds=frozenset({"ART-A"}),
                allowedClassification=frozenset({"internal"}), allowExternal=True,
                expiresAt="2027-01-01T00:00:00Z", approvalRef="AP-1")
    base.update(kw)
    return Policy(**base)


def result_item(key="T1", **kw):
    d = {"targetKey": key, "candidates": [{"id": "c"}], "evidenceRefs": [{"artifactId": "ART-A", "quote": "q"}],
         "unresolved": [], "limitations": ["not executed"]}
    d.update(kw)
    return d


def respond(items, targets=("T1",), finish=None, text=None):
    return pp.check_response(text if text is not None else json.dumps({"results": items}),
                             targets, {"ART-A"}, finish)


def rtl_task(allowed):
    refs = (ContextSlice("ART-RTL", "R-0", 0, 10, "a" * 64),)
    return TaskRequest("TASK-1", "propose_rtl_links", "IP-FIFO", "b" * 64, "DEFAULT", refs, "internal", allowed)


def spec(provider_id, local):
    return ProviderSpec(provider_id, "M", frozenset({"propose_rtl_links"}), 1_000_000,
                        frozenset({"internal"}), is_local=local)


class FakeResponse:
    status = 200

    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def geturl(self):
        return "https://api.openai.com/v1/responses"

    def read(self, _limit):
        return self.body


def adapter_call(opener):
    request = ModelRequest.from_dict(dict(requestId="R", taskId="T", role="review", templateVersion="v1",
        contextManifestRef="M", allowedTargetKeys=["T1"], outputSchemaRef="S", maxOutputTokens=100,
        timeoutMs=1000, policyRef="pol"))
    adapter = ResponsesAdapter("P1", "m", "https://api.openai.com/v1", "ACC_KEY",
        ai_policy=work_policy(), ai_policy_external_send_enabled=True,
        send_policy=send_policy("P1", ("ART-A",)),
        context_resolver=lambda _: dict(materials=[dict(artifactId="ART-A", text="q", classification="internal")],
                                        allowedArtifactIds=["ART-A"]))
    with patch.dict(os.environ, {"ACC_KEY": "sk-ACCEPTANCE-SECRET"}), patch("providers._open_provider", opener):
        return adapter.run(request)


class AI8701ExternalOff(unittest.TestCase):
    def test_non_ai_function_works_with_external_off(self):
        plan = TaskRouter(large_context_threshold=10**9, envelope_reserve=0).plan(
            rtl_task(True), [spec("LOCAL", True)], external_send_enabled=False)
        self.assertEqual(plan.status, "queued")
        self.assertTrue(check_send(policy(allowExternal=False), LOCAL, MANIFEST, NOW)["status"] == "allow")

    def test_unlisted_artifact_not_sent(self):
        d = check_send(policy(), REMOTE, MANIFEST + [{"artifactId": "ART-B", "classification": "internal"}], NOW)
        self.assertEqual(d["status"], "blocked")
        self.assertEqual(d["counts"]["artifactViolations"], 1)

    def test_remote_provider_not_routed_when_external_off(self):
        plan = TaskRouter(large_context_threshold=10**9, envelope_reserve=0).plan(
            rtl_task(True), [spec("REMOTE", False)], external_send_enabled=False)
        self.assertEqual(plan.assignments, ())
        self.assertNotEqual(plan.status, "queued")


class AI8702Resume(unittest.TestCase):
    def run_existing(self, name):
        import sys as _trace_sys
        from pathlib import Path as _TracePath
        _trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
        from unit import test_task_execution as mod
        result = unittest.TestResult()
        unittest.defaultTestLoader.loadTestsFromName(
            "TaskExecutionTests." + name, mod).run(result)
        return result

    def test_cancel_then_resume_keeps_all_targets(self):
        r = self.run_existing("test_cancel_checkpoints_completed_batches_and_resume_skips_them")
        self.assertTrue(r.wasSuccessful(), r.failures + r.errors)
        self.assertEqual(r.testsRun, 1)

    def test_unfinished_range_stays_unprocessed_on_cancel(self):
        r = self.run_existing("test_cancel_keeps_later_provider_results_for_resume")
        self.assertTrue(r.wasSuccessful(), r.failures + r.errors)
        self.assertEqual(r.testsRun, 1)

    def test_snapshot_change_stops_job_instead_of_resuming(self):
        r = self.run_existing("test_snapshot_change_stops_running_job_at_next_batch")
        self.assertTrue(r.wasSuccessful(), r.failures + r.errors)
        self.assertEqual(r.testsRun, 1)


class AI8703EvidenceAndVersion(unittest.TestCase):
    def test_valid_evidence_accepted(self):
        self.assertEqual(respond([result_item()])["status"], "success")

    def test_missing_evidence_artifact_rejected(self):
        r = respond([result_item(evidenceRefs=[{"artifactId": "ART-NONE", "quote": "q"}])])
        self.assertEqual((r["committed"], r["unprocessed"]), ([], ["T1"]))
        r = respond([result_item(evidenceRefs=[])])
        self.assertEqual(r["committed"], [])

    def test_version_mismatch_rejected(self):
        model = SimpleNamespace(config={"projectId": "IP-FIFO"}, snapshot_id="NEW", profile="DEFAULT", sources={})
        with self.assertRaises(ValueError):
            task_router.validate_rtl_response(model, rtl_task(True), None, None, None, {})

    def test_evidence_quote_must_exist_in_material(self):
        # docs/87 AI-87-03: 根拠不存在. The quote text must be checked against the supplied material.
        material = {"ART-A": "the fifo is full when count equals depth"}
        bad = respond([result_item(evidenceRefs=[{"artifactId": "ART-A", "quote": "invented sentence"}])])
        check = getattr(pp, "check_quotes", None)
        self.assertIsNotNone(check, "no quote-existence check exists for evidence refs")
        self.assertEqual(check(bad["committed"], material)["committed"], [])


class AI8704NoAutoApproval(unittest.TestCase):
    def test_candidate_is_not_approved(self):
        r = respond([result_item()])
        self.assertIs(r["approved"], False)
        self.assertEqual(len(r["committed"]), 1)

    def test_model_declared_approval_or_confidence_rejected(self):
        for extra in ({"approved": True}, {"confidence": 0.99}, {"status": "approved"}):
            r = respond([result_item(**extra)])
            self.assertEqual((r["status"], r["committed"], r["approved"]), ("invalid_output", [], False))


class ProvD01(unittest.TestCase):
    def test_external_off_sends_nothing(self):
        d = check_send(policy(allowExternal=False), REMOTE, MANIFEST, NOW)
        self.assertEqual(d["status"], "blocked")
        self.assertIn("external-send-disabled", d["reasons"])

    def test_external_on_allows(self):
        self.assertEqual(check_send(policy(), REMOTE, MANIFEST, NOW)["status"], "allow")

    def test_adapter_makes_no_request_without_key_or_permission(self):
        calls = []
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ACC_KEY", None)
            adapter = ResponsesAdapter("P1", "m", "https://api.openai.com/v1", "ACC_KEY")
            with patch("providers._open_provider", lambda *a, **k: calls.append(a)):
                with self.assertRaises(Exception):
                    adapter.generate(SimpleNamespace(kind="propose_rtl_links", task_id="T", snapshot_id="s",
                                                     profile_id="p"), SimpleNamespace())
        self.assertEqual(calls, [])


class ProvD02(unittest.TestCase):
    def test_contract_case_one_unlisted_artifact_blocks(self):
        case = CASES["PROV-D02"]
        pol = policy(allowedArtifactIds=frozenset(case["input"]["allowed"]))
        manifest = [{"artifactId": a, "classification": "internal"} for a in case["input"]["requested"]]
        d = check_send(pol, REMOTE, manifest, NOW)
        self.assertIs(d["status"] == "allow", case["expected"]["send"])

    def test_block_status_uses_contract_vocabulary(self):
        # docs/87 7.1 and ai-harness-cases PROV-D02 name the status "blocked".
        d = check_send(policy(allowedArtifactIds=frozenset({"ART-X"})), REMOTE, MANIFEST, NOW)
        self.assertEqual(d["status"], CASES["PROV-D02"]["expected"]["status"])

    def test_all_listed_is_allowed(self):
        manifest = [{"artifactId": "ART-A", "classification": "internal"}]
        self.assertEqual(check_send(policy(), REMOTE, manifest, NOW)["status"], "allow")


class ProvD03(unittest.TestCase):
    def test_schema_invalid_rejected(self):
        for text in ('{"results": "x"}', '{"results": [], "extra": 1}', "not json", '{"results": [{"targetKey": "T1"}]}'):
            r = respond(None, text=text)
            self.assertEqual(r["committed"], [], text)
            self.assertIn(r["status"], {"invalid_output", "partial"})

    def test_schema_valid_accepted(self):
        self.assertEqual(respond([result_item()])["committed"][0]["targetKey"], "T1")

    def test_forbidden_request_capability_rejected(self):
        for key in ("tools", "file_ids", "shell"):
            with self.assertRaises(ValueError):
                sanitize_request({key: ["x"]})
        self.assertEqual(sanitize_request({"input": "x"}), {"input": "x"})


class ProvD04(unittest.TestCase):
    def test_timeout_rate_limit_and_refusal_are_distinguishable(self):
        def timeout(*_a, **_k):
            raise TimeoutError("t")

        def rate(*_a, **_k):
            raise urllib.error.HTTPError("https://x", 429, "Too Many Requests", {}, io.BytesIO(b""))

        refusal = FakeResponse(json.dumps({"status": "completed", "output": [
            {"type": "message", "content": [{"type": "refusal", "refusal": "no"}]}]}).encode())
        seen = {name: adapter_call(op).status for name, op in
                (("timeout", timeout), ("rate", rate), ("refusal", lambda *_a, **_k: refusal))}
        self.assertEqual(seen, dict(timeout="timeout", rate="rate_limited", refusal="refused"))

    def test_success_is_distinguished_from_failure(self):
        body = json.dumps({"status": "completed", "output": [{"type": "message", "content": [
            {"type": "output_text", "text": json.dumps({"results": [result_item()]})}]}]}).encode()
        self.assertEqual(adapter_call(lambda *_a, **_k: FakeResponse(body)).status, "success")


class ProvD05(unittest.TestCase):
    def test_length_finish_is_partial_and_not_adopted(self):
        full = json.dumps({"results": [result_item()]})
        for finish in ("length", "max_output_tokens"):
            r = respond(None, text=full, finish=finish)
            self.assertEqual((r["status"], r["committed"], r["unprocessed"]), ("partial", [], ["T1"]))

    def test_normal_finish_commits(self):
        r = respond([result_item()], finish="stop")
        self.assertEqual((r["status"], len(r["committed"])), ("success", 1))


class ProvD06(unittest.TestCase):
    SECRET = "sk-ACCEPTANCE-SECRET"

    def test_log_record_has_no_content_or_key(self):
        d = check_send(policy(), REMOTE, MANIFEST, NOW)
        rec = log_record(policy(), "P1", MANIFEST, d, "body with " + self.SECRET)
        self.assertNotIn(self.SECRET, json.dumps(rec))
        self.assertNotIn("body with", json.dumps(rec))

    def test_failure_does_not_leak_key(self):
        def boom(*_a, **_k):
            raise urllib.error.URLError("failed for key " + self.SECRET)

        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        logging.getLogger().addHandler(handler)
        try:
            result = adapter_call(boom)
            message = repr(result.diagnostics)
        finally:
            logging.getLogger().removeHandler(handler)
        self.assertEqual(result.status, "transport_error")
        self.assertNotIn(self.SECRET, message + stream.getvalue())


class ProvD07(unittest.TestCase):
    def test_non_ai_features_continue_after_provider_failure(self):
        def boom(*_a, **_k):
            raise TimeoutError("t")

        self.assertEqual(adapter_call(boom).status, "timeout")
        from model_loader import load
        model = load(ROOT / "examples/sync_fifo")
        self.assertTrue(model.snapshot_id)

    def test_provider_block_does_not_stop_local_routing(self):
        plan = TaskRouter(large_context_threshold=10**9, envelope_reserve=0).plan(
            rtl_task(True), [spec("REMOTE", False), spec("LOCAL", True)], external_send_enabled=False)
        self.assertEqual({a.provider_id for a in plan.assignments}, {"LOCAL"})


if __name__ == "__main__":
    unittest.main()
