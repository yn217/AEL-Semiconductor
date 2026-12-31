import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ai_policy_gate import gated_dispatch, policy_digest, PolicyApprovalAuthority


class FakeProvider:
    def __init__(self, provider_id="fake", is_local=True):
        self.provider_id, self.is_local, self.calls = provider_id, is_local, 0

    def generate(self):
        self.calls += 1
        return {"candidates": []}


def policy(**over):
    base = dict(approved=True, approvedBy="reviewer", projectRef="P", revision=1, policyDigest="sha256:p1",
                requiredObligationIds=["R1"],
                obligations=[dict(id="R1", applicability="applies")])
    base.update(over)
    base['policyDigest'] = policy_digest(base)
    return base


def authority(pol):
    if not isinstance(pol, dict):
        return PolicyApprovalAuthority()
    return PolicyApprovalAuthority([dict(approved=True, authorityRef="trusted-host", approvalRef="APR-1",
        reviewer=pol.get("approvedBy"), policyDigest=pol.get("policyDigest"),
        projectRef=pol.get("projectRef"), revision=pol.get("revision"))])


def run(pol, provider=None, sensitivity="internal", send=False):
    provider = provider or FakeProvider()
    out = gated_dispatch(pol, provider.generate, provider_id=provider.provider_id,
                         is_local=provider.is_local, sensitivity=sensitivity,
                         external_send_enabled=send, approval_authority=authority(pol), project_ref="P")
    return out, provider


class PolicyGateTest(unittest.TestCase):
    def test_self_approved_policy_cannot_dispatch_without_trusted_scope(self):
        p, provider = policy(), FakeProvider()
        for auth, project in ((None, "P"), (authority(p), "other")):
            out = gated_dispatch(p, provider.generate, provider_id="fake", is_local=True,
                                 sensitivity="internal", approval_authority=auth, project_ref=project)
            self.assertEqual((out["status"], provider.calls), ("unapproved", 0))

    def test_external_send_requires_literal_opt_in_and_known_locality(self):
        approved = policy(allowExternalSend=True)
        for flag in (False, None, 'false', 'true', 1):
            with self.subTest(flag=flag):
                out, provider = run(approved, FakeProvider(is_local=False), send=flag)
                self.assertEqual((out['status'], provider.calls), ('blocked', 0))
        for locality in (None, 'false', 1):
            with self.subTest(locality=locality):
                out, provider = run(approved, FakeProvider(is_local=locality), send=True)
                self.assertEqual((out['status'], provider.calls), ('blocked', 0))
        out, provider = run(approved, FakeProvider(is_local=False), send=True)
        self.assertEqual((out['status'], provider.calls), ('ready', 1))

    def test_policy_changed_after_approval_is_blocked(self):
        p = policy()
        p['allowExternalSend'] = True
        out, provider = run(p)
        self.assertEqual((out['status'], provider.calls), ('unapproved', 0))

    def test_malformed_and_duplicate_obligations_do_not_dispatch(self):
        for p in (policy(forbidden=['bad']), policy(obligations=[dict(id='R1'), dict(id='R1')]),
                  policy(requiredObligationIds=['R1', 'R1'])):
            result, provider = run(p)
            self.assertEqual((result['status'], provider.calls), ('incomplete', 0))

    def test_control_ready_dispatches_once(self):
        out, p = run(policy())
        self.assertEqual((out["status"], out["dispatched"], p.calls), ("ready", True, 1))

    def test_no_policy_and_unapproved_do_not_dispatch(self):
        for pol, status in ((None, "no_policy"), ({}, "no_policy"),
                            (policy(approved=False), "unapproved"),
                            (policy(approvedBy=""), "unapproved")):
            with self.subTest(status=status):
                out, p = run(pol)
                self.assertEqual((out["status"], p.calls), (status, 0))

    def test_incomplete_cases(self):
        cases = [policy(obligations=[]),
                 policy(requiredObligationIds=[]),
                 policy(obligations=[dict(id="R1", applicability="not_applicable")]),
                 policy(obligations=[dict(id="R1", applicability="not_applicable",
                                          justificationRef="j1")]),
                 policy(obligations=[dict(id="R1", applicability="maybe")])]
        for pol in cases:
            with self.subTest(pol=pol):
                out, p = run(pol)
                self.assertEqual((out["status"], p.calls), ("incomplete", 0))

    def test_explicit_no_required_checks_and_approved_not_applicable_are_ready(self):
        out, _ = run(policy(requiredObligationIds=[], noRequiredChecks=True))
        self.assertEqual(out["status"], "ready")
        ok = policy(obligations=[dict(id="R1", applicability="not_applicable",
                                      justificationRef="j1", justificationApproved=True)])
        self.assertEqual(run(ok)[0]["status"], "ready")

    def test_forbidden_conditions_block(self):
        cases = [policy(forbidden=dict(providers=["fake"])),
                 policy(forbidden=dict(sensitivities=["internal"]))]
        for pol in cases:
            with self.subTest(pol=pol):
                out, p = run(pol)
                self.assertEqual((out["status"], p.calls), ("blocked", 0))

    def test_external_send_requires_policy_and_enablement(self):
        remote = FakeProvider("remote", is_local=False)
        for pol, send in ((policy(), True), (policy(allowExternalSend=True), False),
                          (policy(allowExternalSend=True, forbidden=dict(externalSend=True)), True)):
            with self.subTest(send=send):
                out, _ = run(pol, remote, send=send)
                self.assertEqual((out["status"], remote.calls), ("blocked", 0))
        out, _ = run(policy(allowExternalSend=True), remote, send=True)
        self.assertEqual((out["status"], remote.calls), ("ready", 1))


class RouterIntegrationTest(unittest.TestCase):
    """Policy gate wired into task_router execute_* and the Responses adapter."""

    def setUp(self):
        import task_router
        from types import SimpleNamespace
        self.tr, self.ns = task_router, SimpleNamespace
        self.task = SimpleNamespace(sensitivity="internal", kind="propose_rtl_links", project_id="P")
        self.reads = 0

    def assignment(self, p):
        return self.ns(provider_id=p.provider_id, model_id="m", is_local=p.is_local)

    def call(self, fn, pol, p, send=False, **kw):
        p.model_id = "m"
        p.policy_approval_authority = authority(getattr(p, 'ai_policy', None) if pol is self.tr.NO_GATE else pol)
        def read(ref):
            self.reads += 1
            return b""
        a = self.assignment(p)
        extra = dict(ai_policy=pol) if pol is not self.tr.NO_GATE else {}
        extra.update(kw)
        return fn(None, self.task, None, a, read, p, external_send_enabled=send, **extra)

    def fns(self):
        t = self.tr
        return [t.execute_assignment, t.execute_requirement_assignment, t.execute_checkpoint_link_assignment,
                t.execute_change_impact_assignment, t.execute_conflict_review_assignment,
                t.execute_pattern_assignment]

    def test_non_ready_policy_never_reads_sends_or_returns(self):
        remote = FakeProvider("remote", is_local=False)
        cases = [(None, "no_policy"), (policy(approved=False), "unapproved"),
                 (policy(obligations=[]), "incomplete"),
                 (policy(forbidden=dict(providers=["fake"])), "blocked")]
        for fn in self.fns():
            for pol, status in cases:
                with self.subTest(fn=fn.__name__, status=status):
                    p = FakeProvider()
                    with self.assertRaises(self.tr.PolicyNotReady) as cm:
                        self.call(fn, pol, p)
                    self.assertEqual((cm.exception.verdict["status"], p.calls, self.reads), (status, 0, 0))
            with self.subTest(fn=fn.__name__, status="external"):
                with self.assertRaises(self.tr.PolicyNotReady) as cm:
                    self.call(fn, policy(), remote, send=True)
                self.assertEqual((cm.exception.verdict["status"], remote.calls, self.reads), ("blocked", 0, 0))

    def test_ready_policy_proceeds_to_materialize_and_provider(self):
        from unittest.mock import patch
        sentinel = {"ok": True}
        for fn in self.fns():
            with self.subTest(fn=fn.__name__):
                p = FakeProvider()
                p.generate = lambda task, mat, p=p: setattr(p, "calls", p.calls + 1) or {}
                with patch.object(self.tr.TaskRouter, "materialize", return_value="mat"), \
                     patch.object(self.tr, "validate_requirement_response", return_value=sentinel), \
                     patch.object(self.tr, "validate_checkpoint_link_response", return_value=sentinel), \
                     patch.object(self.tr, "validate_change_impact_response", return_value=sentinel), \
                     patch.object(self.tr, "validate_conflict_review_response", return_value=sentinel), \
                     patch.object(self.tr, "validate_pattern_response", return_value=sentinel), \
                     patch.object(self.tr, "validate_rtl_response", return_value=sentinel):
                    self.assertIs(self.call(fn, policy(), p), sentinel)
                self.assertEqual(p.calls, 1)

    def test_default_without_policy_blocks_before_materialization(self):
        from unittest.mock import patch
        p = FakeProvider()
        p.generate = lambda task, mat: {}
        with patch.object(self.tr.TaskRouter, "materialize", return_value="mat") as materialize:
            with self.assertRaises(self.tr.PolicyNotReady) as cm:
                self.call(self.tr.execute_assignment, self.tr.NO_GATE, p)
            self.assertEqual(cm.exception.verdict["status"], "no_policy")
            materialize.assert_not_called()

    def test_configured_adapter_policy_is_used_when_argument_omitted(self):
        from unittest.mock import patch
        p = FakeProvider()
        p.ai_policy = policy()
        p.generate = lambda task, mat: {}
        with patch.object(self.tr.TaskRouter, "materialize", return_value="mat"), \
             patch.object(self.tr, "validate_rtl_response", return_value="v"):
            self.assertEqual(self.call(self.tr.execute_assignment, self.tr.NO_GATE, p), "v")

    def test_responses_adapter_blocks_before_credentials_and_network(self):
        import os
        from unittest.mock import patch
        import providers
        os.environ["GATE_TEST_KEY"] = "k"
        self.addCleanup(os.environ.pop, "GATE_TEST_KEY", None)
        for pol, send in ((None, True), (policy(), True), (policy(allowExternalSend=True), False)):
            with self.subTest(send=send, pol=bool(pol)):
                adapter = providers.ResponsesAdapter("remote", "m", "https://example.invalid", "GATE_TEST_KEY",
                                                     ai_policy=pol, ai_policy_external_send_enabled=send)
                with patch.object(providers, "_open_with_retry") as net, \
                     patch.object(providers, "_open_provider") as net2:
                    with self.assertRaises(self.tr.PolicyNotReady):
                        adapter.generate(self.task, self.ns(contexts=()))
                    self.assertEqual((net.call_count, net2.call_count), (0, 0))


class MissingPolicyInputsTest(unittest.TestCase):
    def test_invalid_required_inventory_or_provider_never_dispatches(self):
        for p, provider in ((policy(requiredObligationIds=4), FakeProvider()),
                            (policy(), FakeProvider(provider_id=" "))):
            out, fake = run(p, provider)
            self.assertEqual((out["status"], fake.calls), ("incomplete", 0))

    def test_invalid_forbidden_rules_cannot_be_silently_ignored(self):
        for forbidden in ([], None, {"provider": ["fake"]}, {"providers": [None]},
                          {"sensitivities": [""]}, {"externalSend": "false"}):
            with self.subTest(forbidden=forbidden):
                out, provider = run(policy(forbidden=forbidden))
                self.assertEqual((out["status"], provider.calls), ("incomplete", 0))

    def test_empty_ids_and_nonhuman_approval_are_rejected(self):
        for pol, status in ((policy(approvedBy=True), "unapproved"),
                            (policy(approvedBy="  "), "unapproved"),
                            (policy(requiredObligationIds=[""], obligations=[dict(id="", applicability="applies")]), "incomplete"),
                            (policy(obligations=[dict(id="R1", applicability="not_applicable", justificationRef=1,
                                                      justificationApproved=True)]), "incomplete")):
            with self.subTest(status=status):
                out, provider = run(pol)
                self.assertEqual((out["status"], provider.calls), (status, 0))

    def test_missing_adapter_metadata_stops_before_dispatch(self):
        from types import SimpleNamespace
        from ai_policy_gate import require_ai_policy, PolicyNotReady
        with self.assertRaises(PolicyNotReady) as cm:
            require_ai_policy(policy(), SimpleNamespace(sensitivity="internal"), SimpleNamespace())
        self.assertEqual(cm.exception.verdict["status"], "incomplete")


class ProductEntryPolicyTest(unittest.TestCase):
    """Server entry: SAEL_AI_WORK_POLICY supplies the policy; an unset variable must refuse dispatch."""

    def wrapped(self, provider, policy_value):
        from serve import SnapshotTaskAdapter
        return SnapshotTaskAdapter(provider, lambda: None, None, policy_value)

    def dispatch(self, adapter):
        from types import SimpleNamespace
        import task_router
        reads = []
        task = SimpleNamespace(sensitivity="internal", kind="propose_rtl_links", project_id="P")
        assignment = SimpleNamespace(provider_id=adapter.provider_id, model_id="m", is_local=adapter.is_local)
        adapter.model_id = "m"
        return task_router.execute_assignment(None, task, None, assignment,
                                              lambda ref: reads.append(ref) or b"", adapter), reads

    def test_policy_from_environment_file_allows_dispatch(self):
        import json, os, tempfile
        from serve import load_ai_work_policy
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "policy.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(policy(), handle)
            with patch.dict(os.environ, {"SAEL_AI_WORK_POLICY": path}):
                loaded = load_ai_work_policy()
        import task_router
        provider = FakeProvider()
        provider.policy_approval_authority = authority(loaded)
        provider.generate = lambda task, mat: setattr(provider, "calls", provider.calls + 1) or {}
        with patch.object(task_router.TaskRouter, "materialize", return_value="mat"), \
             patch.object(task_router, "validate_rtl_response", return_value="v"):
            self.assertEqual(self.dispatch(self.wrapped(provider, loaded))[0], "v")
        self.assertEqual(provider.calls, 1)

    def test_unset_environment_refuses_before_read_or_provider(self):
        import os
        from unittest.mock import patch
        from ai_policy_gate import PolicyNotReady
        from serve import load_ai_work_policy
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SAEL_AI_WORK_POLICY", None)
            loaded = load_ai_work_policy()
        self.assertIsNone(loaded)
        provider = FakeProvider()
        with self.assertRaises(PolicyNotReady) as cm:
            self.dispatch(self.wrapped(provider, loaded))
        self.assertEqual((cm.exception.verdict["status"], provider.calls), ("no_policy", 0))


class ResponsesRunClassificationTest(unittest.TestCase):
    """ResponsesAdapter.run(): the work policy is checked against each material's actual classification."""

    def run_with(self, classification, pol):
        import os
        from unittest.mock import patch
        import providers
        os.environ["GATE_RUN_KEY"] = "k"
        self.addCleanup(os.environ.pop, "GATE_RUN_KEY", None)
        security_confidentiality = providers.security_confidentiality
        send_policy = security_confidentiality.parse_policy(dict(
            id="sp1", allowedProviderIds=["remote"], allowedArtifactIds=["a1"],
            allowedClassification=["internal", "confidential"], allowExternal=True,
            expiresAt="2999-01-01T00:00:00Z", approvalRef="appr-1"))
        materials = [{"artifactId": "a1", "classification": classification, "text": "x"}]
        adapter = providers.ResponsesAdapter(
            "remote", "m", "https://example.invalid", "GATE_RUN_KEY", is_local=False,
            send_policy=send_policy, enforce_send_policy=True, ai_policy=pol,
            policy_approval_authority=authority(pol),
            ai_policy_external_send_enabled=True,
            context_resolver=lambda request: {"projectId": "P", "materials": materials, "allowedArtifactIds": ["a1"]})
        request = providers.ModelRequest(requestId="r1", taskId="t1", role="r", templateVersion="v1",
                               contextManifestRef="c1", allowedTargetKeys=("k1",), outputSchemaRef="s1",
                               maxOutputTokens=100, timeoutMs=1000, policyRef="sp1")
        with patch.object(providers, "_open_with_retry", side_effect=TimeoutError) as net:
            result = adapter.run(request)
        return result, net.call_count

    def test_forbidden_material_classification_is_blocked_before_network(self):
        result, network_calls = self.run_with(
            "confidential", policy(allowExternalSend=True, forbidden=dict(sensitivities=["confidential"])))
        self.assertEqual((result.status, network_calls), ("blocked", 0))
        self.assertIn("sensitivity confidential is forbidden", result.diagnostics)

    def test_allowed_material_classification_reaches_network(self):
        result, network_calls = self.run_with(
            "internal", policy(allowExternalSend=True, forbidden=dict(sensitivities=["confidential"])))
        self.assertEqual((result.status, network_calls), ("timeout", 1))


class ProductNoticeTest(unittest.TestCase):
    def test_advisory_notice_is_shown_even_when_policy_is_configured(self):
        from serve import ai_work_policy_notices, ADVISORY_NOTICE
        self.assertEqual(ai_work_policy_notices(policy()), [ADVISORY_NOTICE])

    def test_unset_policy_shows_no_policy_and_advisory_notices(self):
        from serve import ai_work_policy_notices, ADVISORY_NOTICE
        notices = ai_work_policy_notices(None)
        self.assertEqual(len(notices), 2)
        self.assertIn("no_policy", notices[0])
        self.assertEqual(notices[-1], ADVISORY_NOTICE)


if __name__ == "__main__":
    unittest.main()
