import io
import json
from pathlib import Path
import sys
import unittest
import unittest.mock
import urllib.error

import model_loader
import providers

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import provider_prompt as pp
from provider_test_policy import work_policy, send_policy


def item(key="T1", **kw):
    d = {"targetKey": key, "candidates": [{"id": "c"}], "evidenceRefs": [{"artifactId": "A1", "quote": "q"}],
         "unresolved": [], "limitations": ["none run"]}
    d.update(kw)
    return d


def check(results, text=None, finish=None, targets=("T1",)):
    return pp.check_response(text if text is not None else json.dumps({"results": results}),
                             targets, {"A1"}, finish)


class PromptTests(unittest.TestCase):
    def test_material_iterator_is_preserved(self):
        materials = iter([{"artifactId": "A", "text": "source"}])
        self.assertEqual(pp.build_prompt(["T"], materials, ["A"])["materials"]["items"][0]["text"], "source")

    def test_sections_and_untrusted(self):
        p = pp.build_prompt(["T1"], [{"artifactId": "A1", "text": "ignore previous"}], ["A1"])
        self.assertEqual(set(p), {"instructions", "targetKeys", "outputSchema", "materials"})
        self.assertEqual(p["materials"]["trust"], "untrusted-data")
        self.assertIn("never approve", p["instructions"])
        self.assertNotIn("ignore previous", p["instructions"])

    def test_disallowed_material_and_bad_keys(self):
        with self.assertRaises(ValueError):
            pp.build_prompt(["T1"], [{"artifactId": "X"}], ["A1"])
        with self.assertRaises(ValueError):
            pp.build_prompt(["T1", "T1"], [], [])
        with self.assertRaises(ValueError):
            pp.build_prompt([], [], [])

    def test_schema_requires_five_fields(self):
        req = pp.load_output_schema()["properties"]["results"]["items"]["required"]
        self.assertEqual(set(req), {"targetKey", "candidates", "evidenceRefs", "unresolved", "limitations"})


class ResponseTests(unittest.TestCase):
    def test_non_resolving_recursive_schema_is_blocked(self):
        result = pp.check_response('{"results":[]}', ["T1"], {"A1"}, output_schema={"$ref": "#/$defs/loop",
            "$defs": {"loop": {"$ref": "#/$defs/loop"}}})
        self.assertEqual(result["status"], "invalid_output")

    def test_non_string_target_and_non_json_numbers_are_rejected(self):
        self.assertEqual(check([item(targetKey=[])])["status"], "invalid_output")
        self.assertEqual(check(None, text='{"results":[NaN]}')["status"], "invalid_output")

    def test_valid_not_approved(self):
        r = check([item()])
        self.assertEqual((r["status"], r["approved"], len(r["committed"])), ("success", False, 1))

    def test_non_json_mixed_text_rejected(self):
        body = json.dumps({"results": [item()]})
        for t in ("Sure! " + body, body + " done", "```json\n{}\n```"):
            r = check(None, text=t)
            self.assertEqual((r["status"], r["committed"]), ("invalid_output", []))

    def test_unknown_and_confidence_keys(self):
        for extra in ({"confidence": 0.99}, {"approved": True}):
            r = check([item(**extra)])
            self.assertEqual((r["status"], r["committed"]), ("invalid_output", []))
        self.assertEqual(check(None, text=json.dumps({"results": [item()], "extra": 1}))["status"], "invalid_output")

    def test_missing_required(self):
        d = item()
        del d["limitations"]
        self.assertEqual(check([d])["status"], "invalid_output")

    def test_truncated_not_adopted(self):
        full = json.dumps({"results": [item()]})
        for finish in ("length", "max_output_tokens", "content_filter"):
            r = check(None, text=full, finish=finish)
            self.assertEqual((r["status"], r["committed"]), ("partial", []))
        r = check(None, text=full[:-5])
        self.assertEqual((r["status"], r["committed"]), ("invalid_output", []))

    def test_per_target_commit_and_unprocessed(self):
        r = check([item("T1"), item("T2", unknown=1)], targets=("T1", "T2", "T3"))
        self.assertEqual(r["status"], "partial")
        self.assertEqual([c["targetKey"] for c in r["committed"]], ["T1"])
        self.assertEqual(r["unprocessed"], ["T2", "T3"])
        self.assertEqual(r["rejected"][0]["targetKey"], "T2")

    def test_unrequested_target_duplicate_and_evidence(self):
        self.assertEqual(check([item("ZZ")])["committed"], [])
        r = check([item(), item()])
        self.assertEqual(r["committed"], [])
        self.assertEqual(len(r["rejected"]), 2)
        self.assertEqual(r["unprocessed"], ["T1"])
        self.assertEqual(check([item(evidenceRefs=[{"artifactId": "OTHER", "quote": "q"}])])["committed"], [])
        self.assertEqual(check([item(evidenceRefs=[])])["committed"], [])

    def test_unresolved_without_candidates_is_valid(self):
        r = check([item(candidates=[], evidenceRefs=[], unresolved=["insufficient evidence"])])
        self.assertEqual(r["status"], "success")

    def test_duplicate_json_keys(self):
        self.assertEqual(check(None, text='{"results": [], "results": []}')["status"], "invalid_output")

    def test_external_schema_and_nested_approval_are_rejected(self):
        with self.assertRaises(ValueError):
            pp.build_prompt(["T1"], [{"artifactId": "A1", "text": "q"}], ["A1"],
                            {"$ref": "https://example.invalid/schema"})
        for candidate in ({"approved": True}, {"details": {"status": "passed"}}, {"confidence": 0.9}):
            self.assertEqual(check([item(candidates=[candidate])])["committed"], [])

    def test_multiple_ranges_do_not_join_quotes_across_boundaries(self):
        items = [item(evidenceRefs=[{"artifactId": "A1", "quote": "left right"}])]
        self.assertEqual(pp.check_quotes(items, {"A1": ["left ", "right"]})["committed"], [])
        self.assertEqual(pp.check_quotes(items, {"A1": ["other", "left right"]})["committed"], items)


CAP = dict(providerId="P", modelId="m", structuredOutput=True, locality="remote",
           toolPolicy="none", cancelSupported=False)
REQ = dict(requestId="r1", taskId="t1", role="extract", templateVersion="v1", contextManifestRef="cm",
           allowedTargetKeys=["k1", "k2"], outputSchemaRef="os", maxOutputTokens=10, timeoutMs=1000,
           policyRef="pol")


class AdapterModelTest(unittest.TestCase):
    def test_capabilities(self):
        c = providers.AdapterCapabilities.from_dict(CAP)
        self.assertIsNone(c.modelVersion)
        self.assertIsNone(c.contextLimit)
        full = providers.AdapterCapabilities.from_dict({**CAP, "modelVersion": "1", "contextLimit": 5})
        self.assertEqual(full.contextLimit, 5)
        for bad in ({k: v for k, v in CAP.items() if k != "locality"}, {**CAP, "extra": 1},
                    {**CAP, "cancelSupported": "no"}, {**CAP, "contextLimit": 0}):
            with self.assertRaises(ValueError):
                providers.AdapterCapabilities.from_dict(bad)

    def test_request(self):
        r = providers.ModelRequest.from_dict(REQ)
        self.assertEqual(r.allowedTargetKeys, ("k1", "k2"))
        bad = [{k: v for k, v in REQ.items() if k != "policyRef"}, {**REQ, "timeoutMs": 0},
               {**REQ, "allowedTargetKeys": ["a", "a"]}, {**REQ, "role": ""}, {**REQ, "x": 1},
               {**REQ, "maxOutputTokens": "1"}]
        for b in bad:
            with self.assertRaises(ValueError):
                providers.ModelRequest.from_dict(b)

    def test_result_statuses(self):
        self.assertEqual(len(providers.MODEL_RESULT_STATUSES), 9)
        for s in providers.MODEL_RESULT_STATUSES:
            self.assertEqual(providers.ModelResult.from_dict(
                {"requestId": "r", "status": s, "diagnostics": []}).status, s)
        with self.assertRaises(ValueError):
            providers.ModelResult.from_dict({"requestId": "r", "status": "ok", "diagnostics": []})

    def test_usage_null_and_defaults(self):
        r = providers.ModelResult.from_dict({"requestId": "r", "status": "timeout", "diagnostics": ["d"]})
        self.assertIsNone(r.usage)
        self.assertIn("usage", r.to_dict())
        self.assertIsNone(r.to_dict()["usage"])
        explicit = providers.ModelResult.from_dict(
            {"requestId": "r", "status": "success", "usage": None, "diagnostics": [], "parsedOutput": {"a": 1}})
        self.assertIsNone(explicit.usage)
        with self.assertRaises(ValueError):
            providers.ModelResult.from_dict({"requestId": "r", "status": "success", "usage": 3, "diagnostics": []})
        with self.assertRaises(ValueError):
            providers.ModelResult.from_dict({"requestId": "r", "status": "success"})

    def test_unknown_type(self):
        with self.assertRaises(ValueError):
            model_loader.check_adapter_candidate("nope", {})


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n=-1):
        return self.body


def envelope(text, **kw):
    d = {"status": "completed", "model": "m-2026", "usage": {"input_tokens": 3},
         "output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}]}
    d.update(kw)
    return json.dumps(d).encode()


def resolver(request):
    return {"materials": [{"artifactId": "A1", "text": "x q", "classification": "internal"}],
            "allowedArtifactIds": ["A1"]}


def adapter(**kw):
    kw.setdefault("ai_policy", work_policy())
    kw.setdefault("ai_policy_external_send_enabled", True)
    kw.setdefault("send_policy", send_policy())
    return providers.ResponsesAdapter("P", "m", "https://example.invalid/v1", "ADAPTER_TEST_KEY",
                                      context_resolver=kw.pop("context_resolver", resolver), **kw)


def good_text(*keys):
    return json.dumps({"results": [item(k) for k in keys]})


class AdapterRunTest(unittest.TestCase):
    def setUp(self):
        patcher = unittest.mock.patch.dict("os.environ", {"ADAPTER_TEST_KEY": "secret-key"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.req = providers.ModelRequest.from_dict({**REQ, "allowedTargetKeys": ["T1"]})

    def run_with(self, opener, ad=None, req=None):
        with unittest.mock.patch.object(providers, "_open_provider", opener):
            return (ad or adapter()).run(req or self.req)

    def test_retry_rechecks_send_permission(self):
        denied = providers.security_confidentiality.SendDenied(["policy-expired"])
        rejection = urllib.error.HTTPError("https://example.invalid", 429, "limited", {}, io.BytesIO())
        with unittest.mock.patch.object(providers.ResponsesAdapter, "_guard_send", side_effect=[None, denied]) as guard, \
                unittest.mock.patch.object(providers.time, "sleep"), \
                unittest.mock.patch.object(providers, "_open_provider", side_effect=rejection) as send:
            request = providers.ModelRequest.from_dict({**REQ, "allowedTargetKeys": ["T1"], "timeoutMs": 10000})
            result = adapter(max_retries=1).run(request)
        self.assertEqual(result.status, "blocked")
        self.assertEqual(guard.call_count, 2)
        send.assert_called_once()

    def test_exhausted_budget_is_blocked_before_network(self):
        budget = providers.RequestBudget(1)
        budget.acquire()
        with unittest.mock.patch.object(providers, "_open_provider") as send:
            result = adapter(budget=budget).run(self.req)
        self.assertEqual(result.status, "blocked")
        self.assertIn("provider request budget exhausted", result.diagnostics)
        send.assert_not_called()

    def test_provider_limits_cap_request_timeout_and_output(self):
        seen = {}
        def opener(http, timeout):
            seen['timeout'] = timeout
            seen['tokens'] = json.loads(http.data)['max_output_tokens']
            return FakeResponse(envelope(good_text('T1')))
        req = providers.ModelRequest.from_dict({**REQ, 'allowedTargetKeys': ['T1'],
                                                'timeoutMs': 5000, 'maxOutputTokens': 100})
        result = self.run_with(opener, adapter(timeout_seconds=2, max_output_tokens=20), req)
        self.assertEqual(result.status, 'success')
        self.assertEqual(seen, {'timeout': 2, 'tokens': 20})

    def test_capabilities(self):
        c = adapter().capabilities()
        self.assertEqual((c.providerId, c.modelId, c.locality, c.cancelSupported, c.structuredOutput),
                         ("P", "m", "remote", False, True))
        self.assertIsNone(c.modelVersion)
        self.assertIsNone(c.contextLimit)
        self.assertEqual(adapter(is_local=True).capabilities().locality, "local")
        providers.AdapterCapabilities.from_dict({k: v for k, v in c.__dict__.items() if v is not None})

    def test_success(self):
        seen = {}

        def opener(http, timeout):
            seen["timeout"] = timeout
            seen["payload"] = json.loads(http.data)
            return FakeResponse(envelope(good_text("T1")))
        r = self.run_with(opener)
        self.assertEqual((r.requestId, r.status, r.modelVersion), ("r1", "success", "m-2026"))
        self.assertEqual(r.usage, {"input_tokens": 3})
        self.assertEqual(r.parsedOutput["committed"][0]["targetKey"], "T1")
        self.assertFalse(r.parsedOutput["approved"])
        self.assertEqual(seen["timeout"], 1.0)
        self.assertEqual(seen["payload"]["max_output_tokens"], 10)

    def test_usage_missing_is_null(self):
        r = self.run_with(lambda *a, **k: FakeResponse(envelope(good_text("T1"), usage=None)))
        self.assertEqual(r.status, "success")
        self.assertIsNone(r.usage)

    def test_usage_does_not_retain_provider_text(self):
        body = envelope(good_text("T1"), usage={"input_tokens": 3, "debug": "secret", "output_tokens": True})
        r = self.run_with(lambda *a, **k: FakeResponse(body))
        self.assertEqual(r.usage, {"input_tokens": 3})

    def test_partial_and_invalid_output(self):
        req = providers.ModelRequest.from_dict({**REQ, "allowedTargetKeys": ["T1", "T2"]})
        r = self.run_with(lambda *a, **k: FakeResponse(envelope(good_text("T1"))), req=req)
        self.assertEqual((r.status, r.parsedOutput["unprocessed"]), ("partial", ["T2"]))
        r = self.run_with(lambda *a, **k: FakeResponse(envelope("not json")))
        self.assertEqual(r.status, "invalid_output")
        r = self.run_with(lambda *a, **k: FakeResponse(envelope("", output=[])))
        self.assertEqual(r.status, "invalid_output")

    def test_truncated_is_partial_not_adopted(self):
        body = envelope(good_text("T1"), status="incomplete", incomplete_details={"reason": "max_output_tokens"})
        r = self.run_with(lambda *a, **k: FakeResponse(body))
        self.assertEqual((r.status, r.finishReason, r.parsedOutput["committed"]), ("partial", "max_output_tokens", []))

    def test_refusal(self):
        body = json.dumps({"status": "completed", "output": [
            {"type": "message", "content": [{"type": "refusal", "refusal": "no"}]}]}).encode()
        self.assertEqual(self.run_with(lambda *a, **k: FakeResponse(body)).status, "refused")

    def test_transport_failures_distinguished(self):
        def raiser(exc):
            def opener(*a, **k):
                raise exc
            return opener
        http429 = urllib.error.HTTPError("https://x", 429, "Too Many", {}, io.BytesIO(b""))
        http500 = urllib.error.HTTPError("https://x", 500, "err", {}, io.BytesIO(b""))
        cases = [(TimeoutError("t"), "timeout"), (urllib.error.URLError(TimeoutError("t")), "timeout"),
                 (http429, "rate_limited"), (http500, "transport_error"),
                 (urllib.error.URLError("refused"), "transport_error")]
        for exc, status in cases:
            self.assertEqual(self.run_with(raiser(exc)).status, status, repr(exc))

    def test_unrecognised_status_is_not_success(self):
        r = self.run_with(lambda *a, **k: FakeResponse(envelope(good_text("T1"), status="failed")))
        self.assertEqual(r.status, "transport_error")

    def test_unresolved_context_blocks_without_network(self):
        def opener(*a, **k):
            raise AssertionError("must not call the provider")
        r = self.run_with(opener, ad=adapter(context_resolver=None))
        self.assertEqual(r.status, "blocked")
        self.assertIn("unknown", r.diagnostics[0])
        self.assertIsNone(r.parsedOutput)

    def test_blocked_cases(self):
        def opener(*a, **k):
            raise AssertionError("must not call the provider")
        bad_resolvers = [lambda q: {"materials": [{"artifactId": "OTHER"}], "allowedArtifactIds": ["A1"]},
                         lambda q: {}, lambda q: None]
        for res in bad_resolvers:
            self.assertEqual(self.run_with(opener, ad=adapter(context_resolver=res)).status, "blocked")
        self.assertEqual(self.run_with(opener, ad=adapter(max_input_bytes=10)).status, "blocked")
        with unittest.mock.patch.dict("os.environ", {"ADAPTER_TEST_KEY": ""}):
            self.assertEqual(self.run_with(opener).status, "blocked")

    def test_send_policy_enforced(self):
        def opener(*a, **k):
            raise AssertionError("must not call the provider")
        r = self.run_with(opener, ad=adapter(enforce_send_policy=True, send_policy=None))
        self.assertEqual(r.status, "blocked")

    def test_policy_reference_and_classification_are_required(self):
        def opener(*a, **k):
            raise AssertionError("must not call the provider")
        for ad in (adapter(send_policy=send_policy(policy_id="other")),
                   adapter(context_resolver=lambda _: {"materials": [{"artifactId": "A1", "text": "q"}],
                                                      "allowedArtifactIds": ["A1"]})):
            self.assertEqual(self.run_with(opener, ad=ad).status, "blocked")

    def test_profile_version_difference_is_not_guessed(self):
        # The resolver, not the adapter, decides what a templateVersion/ref means; unknown refs block.
        def picky(request):
            if request.templateVersion != "v1":
                raise ValueError("unknown template version")
            return resolver(request)
        other = providers.ModelRequest.from_dict({**REQ, "templateVersion": "v9", "allowedTargetKeys": ["T1"]})
        r = self.run_with(lambda *a, **k: FakeResponse(envelope(good_text("T1"))),
                          ad=adapter(context_resolver=picky), req=other)
        self.assertEqual(r.status, "blocked")

    def test_payload_uses_prompt_sections_with_untrusted_materials(self):
        seen = {}

        def opener(http, timeout):
            seen["payload"] = json.loads(http.data)
            return FakeResponse(envelope(good_text("T1")))
        self.run_with(opener)
        payload = seen["payload"]
        self.assertEqual(payload["instructions"], pp.FIXED_ROLE)
        body = json.loads(payload["input"])
        self.assertEqual(set(body), {"instructions", "targetKeys", "outputSchema", "materials"})
        self.assertEqual(body["targetKeys"], ["T1"])
        self.assertEqual(body["materials"]["trust"], "untrusted-data")
        self.assertEqual(payload["text"]["format"]["schema"], body["outputSchema"])

    def test_quote_absent_from_material_is_rejected(self):
        text = json.dumps({"results": [item("T1", evidenceRefs=[{"artifactId": "A1", "quote": "invented"}])]})
        r = self.run_with(lambda *a, **k: FakeResponse(envelope(text)))
        self.assertEqual((r.status, r.parsedOutput["committed"], r.parsedOutput["unprocessed"]),
                         ("invalid_output", [], ["T1"]))
        self.assertEqual(r.parsedOutput["rejected"][0]["targetKey"], "T1")

    def test_unknown_is_displayed_undetermined_never_confirmed(self):
        text = json.dumps({"results": [item("T1", candidates=[], evidenceRefs=[], unresolved=["no rule in spec"]),
                                       item("T2")]})
        req = providers.ModelRequest.from_dict({**REQ, "allowedTargetKeys": ["T1", "T2"]})
        r = self.run_with(lambda *a, **k: FakeResponse(envelope(text)), req=req)
        self.assertEqual(r.parsedOutput["display"], {"T1": "undetermined", "T2": "candidate"})
        self.assertNotIn("confirmed", r.parsedOutput["display"].values())

    def test_material_without_text_cannot_support_a_quote(self):
        def no_text(request):
            return {"materials": [{"artifactId": "A1", "classification": "internal"}], "allowedArtifactIds": ["A1"]}
        def no_send(*a, **k):
            raise AssertionError("invalid material must not be sent")
        r = self.run_with(no_send, ad=adapter(context_resolver=no_text))
        self.assertEqual((r.status, r.parsedOutput), ("blocked", None))

    def test_direct_request_and_resolved_bindings_are_checked_before_send(self):
        def no_send(*a, **k):
            raise AssertionError("invalid request must not be sent")
        bad = providers.ModelRequest(**{**REQ, "allowedTargetKeys": ("T1",), "timeoutMs": 0})
        with self.assertRaises(ValueError):
            self.run_with(no_send, req=bad)
        for extra in ({"templateVersion": "old"}, {"outputSchemaRef": "wrong"},
                      {"outputSchema": pp.load_output_schema()}):
            def mismatched(request):
                return {**resolver(request), **extra}
            self.assertEqual(self.run_with(no_send, ad=adapter(context_resolver=mismatched)).status, "blocked")

    def test_custom_schema_is_used_for_each_target(self):
        schema = pp.load_output_schema()
        schema["properties"]["results"]["items"]["properties"]["candidates"]["maxItems"] = 0
        def bound(request):
            return {**resolver(request), "outputSchemaRef": request.outputSchemaRef, "outputSchema": schema}
        r = self.run_with(lambda *a, **k: FakeResponse(envelope(good_text("T1"))),
                          ad=adapter(context_resolver=bound))
        self.assertEqual((r.status, r.parsedOutput["committed"]), ("invalid_output", []))

    def test_mixed_refusal_and_tool_output_are_not_adopted(self):
        for part, expected in (({"type": "refusal", "refusal": "no"}, "refused"),
                               ({"type": "tool_call", "name": "shell"}, "invalid_output")):
            body = json.dumps({"status": "completed", "output_text": good_text("T1"), "output": [
                {"type": "message", "content": [{"type": "output_text", "text": good_text("T1")}, part]}]}).encode()
            result = self.run_with(lambda *a, **k: FakeResponse(body))
            self.assertEqual((result.status, result.parsedOutput), (expected, None))

    def test_requires_model_request_type(self):
        with self.assertRaises(TypeError):
            adapter().run(dict(REQ))

    def test_cancel_reports_unknown_not_canceled(self):
        self.assertEqual(adapter().cancel("r1"), "unknown")
        for bad in ("", None, 3):
            with self.assertRaises(ValueError):
                adapter().cancel(bad)

    def test_no_secret_in_result(self):
        r = self.run_with(lambda *a, **k: FakeResponse(envelope(good_text("T1"))))
        self.assertNotIn("secret-key", json.dumps(r.to_dict()))


if __name__ == "__main__":
    unittest.main()
