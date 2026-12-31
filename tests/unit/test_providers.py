import json
from dataclasses import replace
import os
import tempfile
import unittest
import urllib.error
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import urllib.error
from providers import ResponsesAdapter as RawResponsesAdapter, RequestBudget, load_provider_config
from provider_test_policy import send_policy, work_policy
from task_router import ContextSlice, TaskRequest, TaskRouter
from hashlib import sha256


def ResponsesAdapter(*args, **kwargs):
    kwargs.setdefault("send_policy", send_policy(args[0], ("ART-RTL",)))
    kwargs.setdefault("artifact_classifications", {"ART-RTL":"internal", "ART-SPEC":"internal"})
    return RawResponsesAdapter(*args, ai_policy=work_policy(), ai_policy_external_send_enabled=True, **kwargs)


def load_provider_config_from(config):
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as handle:
        json.dump(config, handle)
        path = handle.name
    try:
        with patch.dict(os.environ, {"SAEL_TEST_KEY": ""}):
            return load_provider_config(path)[0]
    finally:
        os.unlink(path)


class ProviderTests(unittest.TestCase):
    def test_response_deadline_covers_streamed_body(self):
        from sael.ai.providers import _read_response
        class SlowResponse:
            def read1(self, limit):
                return b'x'
        with patch('sael.ai.providers.time.monotonic', side_effect=[0, 2]):
            with self.assertRaises(TimeoutError):
                _read_response(SlowResponse(), 1)

    def test_request_budget_rejects_invalid_limits(self):
        for value in (0, -1, True, 1.5, '2'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                RequestBudget(value)
        budget = RequestBudget(1)
        budget.acquire()
        with self.assertRaisesRegex(RuntimeError, 'budget exhausted'):
            budget.acquire()
        self.assertEqual(budget.used, 1)

    def test_retry_cannot_extend_connection_deadline(self):
        from providers import _open_with_retry
        error = urllib.error.HTTPError('https://example.com', 429, 'limited', {}, BytesIO())
        budget = RequestBudget(2)
        with patch('providers._open_provider', side_effect=error) as call, \
                patch('providers.time.monotonic', side_effect=[10, 10.1, 10.2, 10.5]), \
                patch('providers.time.sleep') as sleep:
            with self.assertRaises(TimeoutError):
                _open_with_retry('request', 1, 2, budget.acquire)
        self.assertEqual((call.call_count, budget.used), (1, 1))
        sleep.assert_not_called()

    def test_authorization_cannot_dispatch_after_deadline(self):
        from providers import _open_with_retry
        with patch('providers.time.monotonic', side_effect=[10, 10.1, 11.2]), \
                patch('providers._open_provider') as send:
            with self.assertRaises(TimeoutError):
                _open_with_retry('request', 1, 0, acquire=lambda: None)
        send.assert_not_called()

    def test_opt_in_retry_only_for_transient_http_rejections(self):
        from providers import _open_with_retry
        def rejection(code, retry_after=None):
            headers = {} if retry_after is None else {"Retry-After": retry_after}
            return urllib.error.HTTPError("https://example.com", code, "rejected", headers, BytesIO())
        with patch("providers._open_provider", side_effect=[rejection(429), rejection(503), "ok"]) as call, \
                patch("providers.time.sleep") as sleep:
            self.assertEqual(_open_with_retry("request", 10, 2), "ok")
            self.assertEqual(call.call_count, 3)
            self.assertEqual([c.args[0] for c in sleep.call_args_list], [1, 2])
        for error, retries in [(rejection(429), 0), (rejection(401), 3),
                               (rejection(429, "120"), 3), (TimeoutError(), 3)]:
            with patch("providers._open_provider", side_effect=error) as call, patch("providers.time.sleep") as sleep:
                with self.assertRaises((urllib.error.HTTPError, TimeoutError)):
                    _open_with_retry("request", 10, retries)
                call.assert_called_once()
                sleep.assert_not_called()

    def setUp(self):
        self.task = SimpleNamespace(task_id="TASK-1", snapshot_id="snap-1", profile_id="default",
                                    kind="propose_rtl_links", sensitivity="internal")
        self.ref = SimpleNamespace(artifact_id="ART-RTL", range_id="RANGE-1",
                                   start_byte=0, end_byte=3, start_line=1,
                                   end_line=1, digest="a" * 64)
        self.assignment = SimpleNamespace(
            preamble=json.dumps({"requirements": []}).encode(),
            contexts=((self.ref, b"rtl"),), input_digest="b" * 64)

    def test_responses_adapter_refuses_remote_dispatch_without_an_approved_policy_and_send_flag(self):
        from ai_policy_gate import PolicyNotReady
        cases = (dict(), dict(ai_policy=work_policy()))
        with patch.dict(os.environ, {"SAEL_TEST_KEY": "k"}), patch("providers._open_provider") as call:
            for kwargs in cases:
                with self.subTest(kwargs=sorted(kwargs)):
                    adapter = RawResponsesAdapter("ASTRA", "configured-model", "https://api.openai.com/v1",
                                                  "SAEL_TEST_KEY", **kwargs)
                    with self.assertRaises(PolicyNotReady):
                        adapter.generate(self.task, self.assignment)
            call.assert_not_called()

    def test_responses_request_is_bounded_structured_and_non_stored(self):
        expected = {"taskId": "TASK-1", "snapshotId": "snap-1",
                    "profileId": "default", "templateVersion": "sael-rtl-v1",
                    "generatedAt": "2026-12-16T10:00:00Z", "proposals": [],
                    "unresolved": [], "searchedArtifactIds": ["ART-RTL"]}
        envelope = json.dumps({"status": "completed", "output": [{"type": "message",
            "content": [{"type": "output_text", "text": json.dumps(expected)}]}]}).encode()

        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def geturl(self): return "https://api.openai.com/v1/responses"
            def read(self, _limit): return envelope

        adapter = ResponsesAdapter("ASTRA", "configured-model", "https://api.openai.com/v1",
                                   "TEST_PROVIDER_KEY", reasoning_effort="high")
        with patch.dict(os.environ, {"TEST_PROVIDER_KEY": "secret-for-test"}), \
                patch("providers._open_provider", return_value=Response()) as call:
            result = adapter.generate(self.task, self.assignment)
        self.assertEqual(result, expected)
        request = call.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.openai.com/v1/responses")
        body = json.loads(request.data)
        self.assertFalse(body["store"])
        self.assertEqual(body["text"]["format"]["type"], "json_schema")
        self.assertEqual(body["model"], "configured-model")
        self.assertEqual(body["reasoning"], {"effort": "high"})

    def test_duplicate_key_in_structured_output_is_rejected(self):
        text = '{"taskId": "TASK-1", "taskId": "TASK-2"}'
        envelope = json.dumps({"status": "completed", "output": [{"type": "message",
            "content": [{"type": "output_text", "text": text}]}]}).encode()

        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def geturl(self): return "https://api.openai.com/v1/responses"
            def read(self, _limit): return envelope

        adapter = ResponsesAdapter("ASTRA", "configured-model", "https://api.openai.com/v1", "TEST_PROVIDER_KEY")
        with patch.dict(os.environ, {"TEST_PROVIDER_KEY": "secret-for-test"}), \
                patch("providers._open_provider", return_value=Response()):
            with self.assertRaisesRegex(ValueError, "duplicate key"):
                adapter.generate(self.task, self.assignment)

    def test_prompt_preflight_matches_wire_size_at_boundary(self):
        assignment = SimpleNamespace(**vars(self.assignment))
        assignment.contexts = ((self.ref, b'ASCII "\n\\\x01'),
                               (self.ref, "日本語😀".encode("utf8")),
                               (self.ref, b"invalid\xff"))
        adapter = ResponsesAdapter("ASTRA", "configured-model", "https://api.openai.com/v1",
                                   "TEST_PROVIDER_KEY", max_input_bytes=1_000_000)
        with patch.dict(os.environ, {"TEST_PROVIDER_KEY": "test"}), \
                patch("providers._open_provider", side_effect=RuntimeError("transport reached")) as call:
            with self.assertRaisesRegex(RuntimeError, "transport reached"):
                adapter.generate(self.task, assignment)
            body = json.loads(call.call_args.args[0].data)
            schema = body["text"]["format"]["schema"]
            size = (len(body["instructions"].encode("utf8")) + len(body["input"].encode("utf8"))
                    + len(json.dumps(schema, ensure_ascii=False, separators=(",", ":")).encode("utf8")))
            call.reset_mock()
            with self.assertRaisesRegex(RuntimeError, "transport reached"):
                replace(adapter, max_input_bytes=size).generate(self.task, assignment)
            self.assertEqual(call.call_count, 1)
            call.reset_mock()
            with self.assertRaisesRegex(ValueError, "serialized provider input"):
                replace(adapter, max_input_bytes=size-1).generate(self.task, assignment)
            call.assert_not_called()

    def test_oversized_ascii_context_is_not_decoded(self):
        class NoDecode(bytes):
            def decode(self, *_args, **_kwargs):
                raise AssertionError("oversized source was decoded")
        assignment = SimpleNamespace(**vars(self.assignment))
        assignment.contexts = ((self.ref, NoDecode(b"x" * 1_000_000)),)
        adapter = ResponsesAdapter("ASTRA", "configured-model", "https://api.openai.com/v1",
                                   "TEST_PROVIDER_KEY", max_input_bytes=15_000)
        with patch.dict(os.environ, {"TEST_PROVIDER_KEY": "test"}), patch("providers._open_provider") as call:
            with self.assertRaisesRegex(ValueError, "serialized provider input"):
                adapter.generate(self.task, assignment)
            call.assert_not_called()

    def test_reasoning_effort_config_is_validated(self):
        config = {"providers": [{"providerId": "ASTRA", "modelId": "configured-model",
            "baseUrl": "https://api.openai.com/v1", "apiKeyEnv": "SAEL_TEST_KEY", "reasoningEffort": "high"}]}
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"SAEL_TEST_KEY": "test"}):
            path = Path(directory) / "providers.json"
            path.write_text(json.dumps(config), encoding="utf8")
            _, adapters = load_provider_config(path)
            self.assertEqual(adapters["ASTRA"].reasoning_effort, "high")
            for value in ("none", "unknown", 1, []):
                config["providers"][0]["reasoningEffort"] = value
                path.write_text(json.dumps(config), encoding="utf8")
                with self.assertRaisesRegex(ValueError, "reasoningEffort"):
                    load_provider_config(path)

    def test_serialized_prompt_budget_fails_closed_before_network(self):
        assignment = SimpleNamespace(**vars(self.assignment))
        assignment.contexts = ((self.ref, b"\n" * 10_000),)
        adapter = ResponsesAdapter("ASTRA", "configured-model", "https://api.openai.com/v1",
                                   "TEST_PROVIDER_KEY", max_input_bytes=15_000)
        self.assertLess(len(assignment.contexts[0][1]), adapter.max_input_bytes)
        with patch.dict(os.environ, {"TEST_PROVIDER_KEY": "secret-for-test"}), \
                patch("providers._open_provider") as call:
            with self.assertRaisesRegex(ValueError, "serialized provider input"):
                adapter.generate(self.task, assignment)
        call.assert_not_called()

    def test_pattern_task_selects_pattern_schema(self):
        expected = {"taskId": "TASK-1", "snapshotId": "snap-1", "profileId": "default",
                    "templateVersion": "sael-pattern-v1", "generatedAt": "2026-12-16T10:00:00Z",
                    "candidates": [], "unresolved": []}
        envelope = json.dumps({"status": "completed", "output_text": json.dumps(expected)}).encode()

        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def geturl(self): return "https://api.openai.com/v1/responses"
            def read(self, _limit): return envelope

        pattern_task = SimpleNamespace(**vars(self.task))
        pattern_task.kind = "propose_pattern"
        pattern_assignment = SimpleNamespace(**vars(self.assignment))
        with patch.dict(os.environ, {"TEST_PROVIDER_KEY": "secret-for-test"}), \
                patch("providers._open_provider", return_value=Response()) as call:
            self.assertEqual(ResponsesAdapter("MODEL-B", "configured-model", "https://api.openai.com/v1",
                "TEST_PROVIDER_KEY").generate(pattern_task, pattern_assignment), expected)
        body = json.loads(call.call_args.args[0].data)
        self.assertEqual(body["text"]["format"]["name"], "sael_verification_pattern_candidates")
        self.assertIn("unresolved", body["text"]["format"]["schema"]["properties"])

    def test_requirement_task_selects_strict_evidence_schema(self):
        expected = {"taskId": "TASK-1", "snapshotId": "snap-1", "profileId": "default",
                    "templateVersion": "sael-requirement-v1", "generatedAt": "2026-12-16T10:00:00Z",
                    "candidates": [], "unresolved": []}
        envelope = json.dumps({"status": "completed", "output_text": json.dumps(expected)}).encode()
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def geturl(self): return "https://api.openai.com/v1/responses"
            def read(self, _limit): return envelope
        task = SimpleNamespace(**vars(self.task)); task.kind = "extract_requirement"
        assignment = SimpleNamespace(**vars(self.assignment))
        assignment.preamble = json.dumps({"artifactId": "ART-SPEC"}).encode()
        with patch.dict(os.environ, {"TEST_PROVIDER_KEY": "secret-for-test"}), \
                patch("providers._open_provider", return_value=Response()) as call:
            self.assertEqual(ResponsesAdapter("ASTRA", "configured-model", "https://api.openai.com/v1",
                "TEST_PROVIDER_KEY", send_policy=send_policy("ASTRA", ("ART-RTL", "ART-SPEC"))).generate(
                task, assignment), expected)
        schema = json.loads(call.call_args.args[0].data)["text"]["format"]["schema"]
        candidate = schema["properties"]["candidates"]["items"]
        self.assertEqual(schema["additionalProperties"], False)
        self.assertIn("quote", candidate["required"])
        self.assertEqual(candidate["additionalProperties"], False)

    def test_conflict_review_selects_rationale_blind_findings_schema(self):
        expected = {"taskId": "TASK-1", "snapshotId": "snap-1", "profileId": "default",
            "templateVersion": "sael-conflict-review-v1", "generatedAt": "2026-12-16T10:00:00Z",
            "verdict": "supported", "summary": "No sourced mismatch found.", "findings": [],
            "limitations": ["No execution was performed."]}
        envelope = json.dumps({"status": "completed", "output_text": json.dumps(expected)}).encode()
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def geturl(self): return "https://api.openai.com/v1/responses"
            def read(self, _limit): return envelope
        review_task = SimpleNamespace(**vars(self.task)); review_task.kind = "review_conflict"
        review_assignment = SimpleNamespace(**vars(self.assignment))
        review_assignment.preamble = json.dumps({"reviewTarget": {"traceId": "TR-1"},
            "requirement": {"statement": "required behavior"}}).encode()
        with patch.dict(os.environ, {"TEST_PROVIDER_KEY": "secret-for-test"}), \
                patch("providers._open_provider", return_value=Response()) as call:
            self.assertEqual(ResponsesAdapter("MODEL-B", "configured-model", "https://api.openai.com/v1",
                "TEST_PROVIDER_KEY").generate(review_task, review_assignment), expected)
        body = json.loads(call.call_args.args[0].data)
        self.assertEqual(body["text"]["format"]["name"], "sael_independent_conflict_review")
        self.assertIn("rationale", body["instructions"])
        self.assertEqual(body["text"]["format"]["schema"]["additionalProperties"], False)

    def test_checkpoint_link_selects_exact_quote_schema(self):
        expected = {"taskId": "TASK-1", "snapshotId": "snap-1", "profileId": "default",
            "templateVersion": "sael-checkpoint-link-v1", "generatedAt": "2026-12-16T10:00:00Z",
            "proposals": [], "unresolved": []}
        envelope = json.dumps({"status": "completed", "output_text": json.dumps(expected)}).encode()
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def geturl(self): return "https://api.openai.com/v1/responses"
            def read(self, _limit): return envelope
        checkpoint_task = SimpleNamespace(**vars(self.task)); checkpoint_task.kind = "propose_checkpoint_links"
        with patch.dict(os.environ, {"TEST_PROVIDER_KEY": "secret-for-test"}), \
                patch("providers._open_provider", return_value=Response()) as call:
            self.assertEqual(ResponsesAdapter("MODEL-B", "configured-model", "https://api.openai.com/v1",
                "TEST_PROVIDER_KEY").generate(checkpoint_task, self.assignment), expected)
        body = json.loads(call.call_args.args[0].data)
        self.assertEqual(body["text"]["format"]["name"], "sael_checkpoint_link_candidates")
        proposal = body["text"]["format"]["schema"]["properties"]["proposals"]["items"]
        self.assertIn("quote", proposal["required"])
        self.assertEqual(proposal["additionalProperties"], False)

    def test_change_impact_selects_source_bound_advisory_schema(self):
        expected = {"taskId": "TASK-1", "snapshotId": "snap-1", "profileId": "default",
            "templateVersion": "sael-change-impact-v1", "generatedAt": "2026-12-16T10:00:00Z",
            "summary": "Review the linked checkpoint.", "findings": [], "unresolved": []}
        envelope = json.dumps({"status": "completed", "output_text": json.dumps(expected)}).encode()
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def geturl(self): return "https://api.openai.com/v1/responses"
            def read(self, _limit): return envelope
        task = SimpleNamespace(**vars(self.task)); task.kind = "review_change_impact"
        task.preamble = json.dumps({"baselineSnapshotId": "base", "changedArtifacts": []}).encode()
        with patch.dict(os.environ, {"TEST_PROVIDER_KEY": "secret-for-test"}), \
                patch("providers._open_provider", return_value=Response()) as call:
            self.assertEqual(ResponsesAdapter("MODEL-B", "configured-model", "https://api.openai.com/v1",
                "TEST_PROVIDER_KEY").generate(task, self.assignment), expected)
        body = json.loads(call.call_args.args[0].data)
        self.assertEqual(body["text"]["format"]["name"], "sael_change_impact_review")
        finding = body["text"]["format"]["schema"]["properties"]["findings"]["items"]
        self.assertIn("quote", finding["required"])
        self.assertEqual(finding["additionalProperties"], False)

    def test_missing_key_fails_before_network(self):
        adapter = ResponsesAdapter("ASTRA", "configured-model", "https://api.openai.com/v1",
                                   "SAEL_TEST_MISSING_KEY")
        with patch.dict(os.environ, {}, clear=False), patch("providers._open_provider") as call:
            os.environ.pop("SAEL_TEST_MISSING_KEY", None)
            with self.assertRaisesRegex(RuntimeError, "credentials"):
                adapter.generate(self.task, self.assignment)
        call.assert_not_called()

    def test_provider_config_registers_but_does_not_enable_missing_credentials(self):
        config = {"providers": [
            {"providerId": "ASTRA", "modelId": "gpt-6.3-astra",
             "baseUrl": "https://api.openai.com/v1", "apiKeyEnv": "SAEL_TEST_MISSING_KEY",
             "capabilities": ["propose_rtl_links", "extract_requirement"],
             "maxInputBytes": 4_000_000, "priority": 100},
            {"providerId": "MODEL-B", "modelId": "gpt-6.2-sol",
             "baseUrl": "https://api.openai.com/v1", "apiKeyEnv": "SAEL_TEST_MISSING_KEY",
             "capabilities": ["propose_rtl_links", "extract_requirement", "propose_pattern", "propose_checkpoint_links", "review_conflict"],
             "maxInputBytes": 524_288, "priority": 10},
        ]}
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as handle:
            json.dump(config, handle)
            path = handle.name
        try:
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("SAEL_TEST_MISSING_KEY", None)
                specs, adapters = load_provider_config(path)
            self.assertEqual([spec.provider_id for spec in specs], ["ASTRA", "MODEL-B"])
            self.assertEqual(specs[1].capabilities, frozenset({"propose_rtl_links", "extract_requirement", "propose_pattern", "propose_checkpoint_links", "review_conflict"}))
            self.assertNotIn("ASTRA", adapters)
            self.assertNotIn("MODEL-B", adapters)
            payload = b"small RTL"
            small_ref = ContextSlice("ART-RTL", "RANGE-S", 0, len(payload), sha256(payload).hexdigest())
            small = TaskRequest("TASK-S", "propose_rtl_links", "IP-FIFO", "snap", "default",
                                (small_ref,), external_allowed=True)
            router = TaskRouter()
            small_plan = router.plan(small, specs, external_send_enabled=True)
            self.assertEqual(small_plan.assignments[0].provider_id, "MODEL-B")
            small_spec_ref = ContextSlice("ART-SPEC", "RANGE-SPEC-SMALL", 0, 10,
                                          sha256(b"small spec").hexdigest())
            small_spec = TaskRequest("TASK-SPEC-SMALL", "extract_requirement", "IP-FIFO", "snap", "default",
                                     (small_spec_ref,), external_allowed=True)
            small_spec_plan = router.plan(small_spec, specs, external_send_enabled=True)
            self.assertEqual(small_spec_plan.assignments[0].provider_id, "MODEL-B")
            large_payload = b"x" * 1_100_000
            large_ref = ContextSlice("ART-RTL", "RANGE-L", 0, len(large_payload),
                                     sha256(large_payload).hexdigest())
            large = TaskRequest("TASK-L", "propose_rtl_links", "IP-FIFO", "snap", "default",
                                (large_ref,), external_allowed=True)
            large_plan = router.plan(large, specs, external_send_enabled=True)
            self.assertEqual(large_plan.assignments[0].provider_id, "ASTRA")
            spec_payload = b"x" * 1_100_000
            spec_ref = ContextSlice("ART-SPEC", "RANGE-SPEC", 0, len(spec_payload), sha256(spec_payload).hexdigest())
            spec_task = TaskRequest("TASK-SPEC", "extract_requirement", "IP-FIFO", "snap", "default",
                                    (spec_ref,), external_allowed=True)
            spec_plan = router.plan(spec_task, specs, external_send_enabled=True)
            self.assertEqual(spec_plan.assignments[0].provider_id, "ASTRA")
        finally:
            os.unlink(path)

    def test_example_provider_config_delegates_fitting_slices_and_reserves_large_tasks(self):
        with patch.dict(os.environ, {"SAEL_OPENAI_API_KEY": ""}):
            specs, adapters = load_provider_config(ROOT / "provider-config.example.json")
        self.assertEqual(adapters, {})
        router = TaskRouter()
        def ref(artifact, range_id, size):
            return ContextSlice(artifact, range_id, 0, size, "a" * 64)
        mixed = TaskRequest("TASK-MIXED", "propose_rtl_links", "IP-FIFO", "snap", "default",
            (ref("ART-RTL", "SMALL", 100_000), ref("ART-RTL", "LARGE", 600_000)),
            external_allowed=True)
        mixed_plan = router.plan(mixed, specs, external_send_enabled=True)
        self.assertEqual([(item.provider_id, [part.range_id for part in item.slices])
            for item in mixed_plan.assignments], [("MODEL-B", ["SMALL"]), ("ASTRA", ["LARGE"])])
        large = TaskRequest("TASK-PATTERN-LARGE", "propose_pattern", "IP-FIFO", "snap", "default",
            (ref("REQ-A", "RANGE-A", 600_000), ref("REQ-B", "RANGE-B", 500_000)),
            external_allowed=True)
        large_plan = router.plan(large, specs, external_send_enabled=True)
        self.assertEqual(large_plan.status, "queued")
        self.assertEqual({item.provider_id for item in large_plan.assignments}, {"ASTRA"})

    def _adapter(self, **kw):
        return ResponsesAdapter("ASTRA", "configured-model", "https://api.openai.com/v1",
                                "SAEL_TEST_KEY", **kw)

    def _rejection(self, code):
        return urllib.error.HTTPError("https://api.openai.com/v1/responses", code, "rejected", {}, BytesIO())

    def test_router_denies_external_calls_without_both_permissions(self):
        spec = load_provider_config_from({"providers": [
            {"providerId": "ASTRA", "modelId": "m", "baseUrl": "https://api.openai.com/v1",
             "apiKeyEnv": "SAEL_TEST_KEY"}]})
        payload = b"rtl"
        ref = ContextSlice("ART-RTL", "R1", 0, 3, sha256(payload).hexdigest())
        def plan(allowed, enabled, specs=spec):
            task = TaskRequest("TASK-P", "propose_rtl_links", "IP-FIFO", "snap", "default", (ref,),
                               external_allowed=allowed)
            return TaskRouter().plan(task, specs, external_send_enabled=enabled)
        self.assertEqual(plan(True, True).status, "queued")
        for allowed, enabled in [(False, True), (True, False), (False, False)]:
            denied = plan(allowed, enabled)
            self.assertEqual((denied.status, denied.assignments), ("needs_input", ()))
        # capability not declared (default is propose_rtl_links only)
        task = TaskRequest("TASK-C", "extract_requirement", "IP-FIFO", "snap", "default", (ref,), external_allowed=True)
        self.assertEqual(TaskRouter().plan(task, spec, external_send_enabled=True).status, "needs_input")
        self.assertEqual(plan(True, True, tuple(replace(s, enabled=False) for s in spec)).status, "needs_input")

    def test_fake_provider_limits_timeout_and_output_cap(self):
        from providers import MAX_OUTPUT_BYTES
        class Response:
            status = 200
            def __init__(self, body): self.body, self.limits = body, []
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def geturl(self): return "https://api.openai.com/v1/responses"
            def read(self, limit):
                self.limits.append(limit)
                return self.body[:limit]
        adapter = self._adapter(timeout_seconds=7, max_output_tokens=321)
        env = {"SAEL_TEST_KEY": "secret-for-test"}
        with patch.dict(os.environ, env), patch("providers._open_provider", side_effect=TimeoutError()) as call:
            with self.assertRaisesRegex(RuntimeError, "provider request failed"):
                adapter.generate(self.task, self.assignment)
        call.assert_called_once()
        self.assertEqual(call.call_args.kwargs["timeout"], 7)
        self.assertEqual(json.loads(call.call_args.args[0].data)["max_output_tokens"], 321)
        # a timeout is never retried even when retries are enabled
        with patch.dict(os.environ, env), patch("providers._open_provider", side_effect=TimeoutError()) as call,                 patch("providers.time.sleep") as sleep:
            with self.assertRaises(RuntimeError):
                self._adapter(max_retries=3).generate(self.task, self.assignment)
        call.assert_called_once()
        sleep.assert_not_called()
        # oversized response is read with a hard cap and rejected
        big = Response(b"x" * (MAX_OUTPUT_BYTES + 10))
        with patch.dict(os.environ, env), patch("providers._open_provider", return_value=big):
            with self.assertRaisesRegex(RuntimeError, "exceeded"):
                adapter.generate(self.task, self.assignment)
        self.assertEqual(big.limits, [MAX_OUTPUT_BYTES + 1])
        # normal-size response still succeeds
        ok = Response(json.dumps({"status": "completed", "output_text": "{}"}).encode())
        with patch.dict(os.environ, env), patch("providers._open_provider", return_value=ok):
            self.assertEqual(adapter.generate(self.task, self.assignment), {})
        # non-200 and incomplete responses fail
        bad = Response(b"{}"); bad.status = 202
        with patch.dict(os.environ, env), patch("providers._open_provider", return_value=bad):
            with self.assertRaisesRegex(RuntimeError, "failed"):
                adapter.generate(self.task, self.assignment)
        inc = Response(json.dumps({"status": "incomplete"}).encode())
        with patch.dict(os.environ, env), patch("providers._open_provider", return_value=inc):
            with self.assertRaisesRegex(ValueError, "incomplete"):
                adapter.generate(self.task, self.assignment)

    def test_retry_budget_is_bounded_and_default_is_off(self):
        env = {"SAEL_TEST_KEY": "secret-for-test"}
        self.assertEqual(self._adapter().max_retries, 0)
        for retries, calls in [(0, 1), (2, 3)]:
            with patch.dict(os.environ, env), patch("providers.time.sleep"),                     patch("providers._open_provider", side_effect=lambda *a, **k: (_ for _ in ()).throw(self._rejection(503))) as call:
                with self.assertRaisesRegex(RuntimeError, "provider request failed"):
                    self._adapter(max_retries=retries).generate(self.task, self.assignment)
            self.assertEqual(call.call_count, calls)
        with patch.dict(os.environ, env), patch("providers._open_provider", side_effect=self._rejection(401)) as call:
            with self.assertRaises(RuntimeError):
                self._adapter(max_retries=3).generate(self.task, self.assignment)
        call.assert_called_once()

    def test_config_rejects_out_of_range_limits_and_never_declares_local(self):
        base = {"providerId": "ASTRA", "modelId": "m", "baseUrl": "https://api.openai.com/v1", "apiKeyEnv": "SAEL_TEST_KEY"}
        for extra in [{"maxRetries": 4}, {"maxRetries": -1}, {"maxRetries": True}, {"timeoutSeconds": 0},
                      {"maxOutputTokens": 0}, {"maxInputBytes": 0}, {"maxConcurrentRequests": 9},
                      {"isLocal": True}, {"capabilities": ["unknown"]}]:
            with self.assertRaises(ValueError, msg=str(extra)):
                load_provider_config_from({"providers": [dict(base, **extra)]})
        self.assertFalse(load_provider_config_from({"providers": [base]})[0].is_local)

    def test_remote_provider_rejects_non_https(self):
        adapter = ResponsesAdapter("ASTRA", "configured-model", "http://example.test/v1",
                                   "SAEL_TEST_KEY")
        with patch.dict(os.environ, {"SAEL_TEST_KEY": "secret-for-test"}), \
                patch("providers._open_provider") as call:
            with self.assertRaisesRegex(ValueError, "HTTPS"):
                adapter.generate(self.task, self.assignment)
        call.assert_not_called()

    def test_redirect_cannot_change_provider_origin(self):
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def geturl(self): return "https://other.example/v1/responses"
            def read(self, _limit): return b"{}"

        adapter = ResponsesAdapter("ASTRA", "configured-model", "https://api.openai.com/v1",
                                   "SAEL_TEST_KEY")
        with patch.dict(os.environ, {"SAEL_TEST_KEY": "secret-for-test"}), \
                patch("providers._open_provider", return_value=Response()):
            with self.assertRaisesRegex(RuntimeError, "redirected"):
                adapter.generate(self.task, self.assignment)

    def _ok_response(self):
        expected = {"taskId": "TASK-1"}
        envelope = json.dumps({"status": "completed", "output_text": json.dumps(expected)}).encode()

        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def geturl(self): return "https://api.openai.com/v1/responses"
            def read(self, _limit): return envelope
        return Response(), expected

    def _adapter(self, **kw):
        return ResponsesAdapter("ASTRA", "m", "https://api.openai.com/v1", "SAEL_TEST_KEY", **kw)

    def test_retries_transient_errors_up_to_limit(self):
        ok, expected = self._ok_response()
        err = urllib.error.HTTPError("https://x", 503, "unavail", {}, BytesIO())
        with patch.dict(os.environ, {"SAEL_TEST_KEY": "k"}), patch("providers.time.sleep"), \
                patch("providers._open_provider", side_effect=[err, err, ok]) as call:
            self.assertEqual(self._adapter(max_retries=2).generate(self.task, self.assignment), expected)
        self.assertEqual(call.call_count, 3)
        with patch.dict(os.environ, {"SAEL_TEST_KEY": "k"}), patch("providers.time.sleep"), \
                patch("providers._open_provider", side_effect=[err, err, err, ok]) as call:
            with self.assertRaisesRegex(RuntimeError, "request failed"):
                self._adapter(max_retries=2).generate(self.task, self.assignment)
        self.assertEqual(call.call_count, 3)

    def test_non_transient_error_is_not_retried(self):
        err = urllib.error.HTTPError("https://x", 401, "denied", {}, None)
        with patch.dict(os.environ, {"SAEL_TEST_KEY": "k"}), \
                patch("providers._open_provider", side_effect=err) as call:
            with self.assertRaisesRegex(RuntimeError, "request failed"):
                self._adapter(max_retries=3).generate(self.task, self.assignment)
        self.assertEqual(call.call_count, 1)

    def test_request_budget_counts_retries_and_blocks_before_network(self):
        ok, _ = self._ok_response()
        adapter = self._adapter(max_retries=2, budget=RequestBudget(2))
        err = urllib.error.HTTPError("https://x", 429, "limited", {}, BytesIO())
        with patch.dict(os.environ, {"SAEL_TEST_KEY": "k"}), patch("providers.time.sleep"), \
                patch("providers._open_provider", side_effect=[err, err, ok]) as call:
            with self.assertRaisesRegex(RuntimeError, "budget exhausted"):
                adapter.generate(self.task, self.assignment)
            self.assertEqual(call.call_count, 2)
            with self.assertRaisesRegex(RuntimeError, "budget exhausted"):
                adapter.generate(self.task, self.assignment)
            self.assertEqual(call.call_count, 2)

    def test_config_validates_retry_and_budget(self):
        def load(**extra):
            entry = {"providerId": "ASTRA", "modelId": "m", "baseUrl": "https://api.openai.com/v1",
                     "apiKeyEnv": "SAEL_TEST_KEY", **extra}
            with tempfile.TemporaryDirectory() as d:
                path = Path(d) / "c.json"
                path.write_text(json.dumps({"providers": [entry]}), encoding="utf-8")
                return load_provider_config(path)
        with patch.dict(os.environ, {"SAEL_TEST_KEY": "k"}):
            _, adapters = load(maxRetries=2, maxRequests=10)
            self.assertEqual(adapters["ASTRA"].max_retries, 2)
            self.assertEqual(adapters["ASTRA"].budget.max_requests, 10)
            for bad in ({"maxRetries": 4}, {"maxRetries": True}, {"maxRequests": 0}):
                with self.assertRaises(ValueError):
                    load(**bad)


if __name__ == "__main__":
    unittest.main()
