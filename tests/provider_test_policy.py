"""Explicit, isolated provider permissions for mocked adapter tests."""
from ai_policy_gate import policy_digest
from security_confidentiality import parse_policy


def work_policy():
    policy = dict(approved=True, approvedBy="test-reviewer", allowExternalSend=True,
                  requiredObligationIds=["R1"], obligations=[dict(id="R1", applicability="applies")])
    policy["policyDigest"] = policy_digest(policy)
    return policy


def send_policy(provider="P", artifacts=("A1",), policy_id="pol"):
    return parse_policy(dict(id=policy_id, allowedProviderIds=[provider], allowedArtifactIds=list(artifacts),
                             allowedClassification=["internal"], allowExternal=True,
                             expiresAt="2099-01-01T00:00:00Z", approvalRef="test-review"))
