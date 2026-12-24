"""EXT-136 candidate: check the AI work policy before any provider dispatch.

Additive only. Evaluating a policy never approves a candidate; it only decides
whether the injected executor may be called. Statuses are kept distinct:
no_policy / unapproved / incomplete / blocked / ready.
"""
from __future__ import annotations

NO_POLICY = "no_policy"
UNAPPROVED = "unapproved"
INCOMPLETE = "incomplete"
BLOCKED = "blocked"
READY = "ready"


def evaluate_policy(policy, *, provider_id, is_local, sensitivity, external_send_enabled=False):
    """Return {status, diagnostics}. Pure; performs no I/O."""
    if not isinstance(policy, dict) or not policy:
        return dict(status=NO_POLICY, diagnostics=["no policy supplied"])
    if policy.get("approved") is not True or not policy.get("approvedBy") or not policy.get("policyDigest"):
        return dict(status=UNAPPROVED, diagnostics=["policy is not approved for this digest"])

    forbidden = policy.get("forbidden") or {}
    violations = []
    if provider_id in (forbidden.get("providers") or ()):
        violations.append(f"provider {provider_id} is forbidden")
    if sensitivity in (forbidden.get("sensitivities") or ()):
        violations.append(f"sensitivity {sensitivity} is forbidden")
    if not is_local:
        if forbidden.get("externalSend") or policy.get("allowExternalSend") is not True:
            violations.append("external send is not permitted by policy")
        if not external_send_enabled:
            violations.append("external send is disabled")
    if violations:
        return dict(status=BLOCKED, diagnostics=violations)

    required = policy.get("requiredObligationIds")
    declared = {item.get("id"): item for item in policy.get("obligations") or () if isinstance(item, dict)}
    problems = []
    if not isinstance(required, list) or (not required and policy.get("noRequiredChecks") is not True):
        problems.append("required obligation set is empty without an explicit no_required_checks")
    for rid in required or ():
        item = declared.get(rid)
        if item is None:
            problems.append(f"obligation {rid} is missing")
        elif item.get("applicability") == "not_applicable":
            if not item.get("justificationRef") or item.get("justificationApproved") is not True:
                problems.append(f"obligation {rid} lacks an approved not-applicable basis")
        elif item.get("applicability") != "applies":
            problems.append(f"obligation {rid} has unknown applicability")
    if problems:
        return dict(status=INCOMPLETE, diagnostics=problems)
    return dict(status=READY, diagnostics=[])


NO_GATE = object()


class PolicyNotReady(Exception):
    """Raised before any source read, external send or candidate output."""

    def __init__(self, verdict):
        super().__init__(f"AI work policy is {verdict['status']}: {'; '.join(verdict['diagnostics'])}")
        self.verdict = verdict


def require_ai_policy(policy, task, adapter, external_send_enabled=False):
    """No-op when the caller did not opt in (NO_GATE); otherwise raise unless ready."""
    if policy is NO_GATE:
        return None
    verdict = evaluate_policy(policy, provider_id=adapter.provider_id, is_local=adapter.is_local,
                              sensitivity=task.sensitivity, external_send_enabled=external_send_enabled)
    if verdict["status"] != READY:
        raise PolicyNotReady(verdict)
    return verdict


def gated_dispatch(policy, execute, *, provider_id, is_local, sensitivity, external_send_enabled=False):
    """Call execute() only when the policy is ready; otherwise return the gate verdict."""
    verdict = evaluate_policy(policy, provider_id=provider_id, is_local=is_local,
                              sensitivity=sensitivity, external_send_enabled=external_send_enabled)
    if verdict["status"] != READY:
        return dict(verdict, dispatched=False, result=None)
    return dict(verdict, dispatched=True, result=execute())
