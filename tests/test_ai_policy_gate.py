import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ai_policy_gate import gated_dispatch


class FakeProvider:
    def __init__(self, provider_id="fake", is_local=True):
        self.provider_id, self.is_local, self.calls = provider_id, is_local, 0

    def generate(self):
        self.calls += 1
        return {"candidates": []}


def policy(**over):
    base = dict(approved=True, approvedBy="reviewer", policyDigest="sha256:p1",
                requiredObligationIds=["R1"],
                obligations=[dict(id="R1", applicability="applies")])
    base.update(over)
    return base


def run(pol, provider=None, sensitivity="internal", send=False):
    provider = provider or FakeProvider()
    out = gated_dispatch(pol, provider.generate, provider_id=provider.provider_id,
                         is_local=provider.is_local, sensitivity=sensitivity,
                         external_send_enabled=send)
    return out, provider


class PolicyGateTest(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
