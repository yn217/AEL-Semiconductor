"""EXT-136 candidate: check the AI work policy before any provider dispatch.

Additive only. Evaluating a policy never approves a candidate; it only decides
whether the injected executor may be called. Statuses are kept distinct:
no_policy / unapproved / incomplete / blocked / ready.
"""
from __future__ import annotations
import hashlib
import json

NO_POLICY = "no_policy"
UNAPPROVED = "unapproved"
INCOMPLETE = "incomplete"
BLOCKED = "blocked"
READY = "ready"


def policy_digest(policy):
    body = {k: v for k, v in policy.items() if k not in ('approved', 'approvedBy', 'policyDigest')}
    raw = json.dumps(body, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)
    return 'sha256:' + hashlib.sha256(raw.encode()).hexdigest()


def evaluate_policy(policy, *, provider_id, is_local, sensitivity, external_send_enabled=False):
    """Return {status, diagnostics}. Pure; performs no I/O."""
    if not isinstance(policy, dict) or not policy:
        return dict(status=NO_POLICY, diagnostics=["no policy supplied"])
    if (policy.get("approved") is not True or not isinstance(policy.get("approvedBy"), str)
            or not policy["approvedBy"].strip() or not isinstance(policy.get("policyDigest"), str)
            or not policy["policyDigest"]):
        return dict(status=UNAPPROVED, diagnostics=["policy is not approved for this digest"])
    try:
        digest = policy_digest(policy)
    except (ValueError, TypeError):
        return dict(status=UNAPPROVED, diagnostics=["policy cannot be canonicalized"])
    if policy['policyDigest'] != digest:
        return dict(status=UNAPPROVED, diagnostics=["policy content differs from approved digest"])

    if not isinstance(provider_id, str) or not provider_id.strip() or not isinstance(sensitivity, str) or not sensitivity.strip():
        return dict(status=INCOMPLETE, diagnostics=["provider identity or sensitivity is unknown"])
    forbidden = policy.get("forbidden", {})
    if (not isinstance(forbidden, dict) or set(forbidden) - {"providers", "sensitivities", "externalSend"}
            or ("externalSend" in forbidden and type(forbidden["externalSend"]) is not bool)
            or any(not isinstance(forbidden.get(k, []), list) or
                   any(not isinstance(v, str) or not v.strip() for v in forbidden.get(k, []))
                   for k in ("providers", "sensitivities"))):
        return dict(status=INCOMPLETE, diagnostics=["invalid forbidden rules"])
    violations = []
    if provider_id in (forbidden.get("providers") or ()):
        violations.append(f"provider {provider_id} is forbidden")
    if sensitivity in (forbidden.get("sensitivities") or ()):
        violations.append(f"sensitivity {sensitivity} is forbidden")
    if not isinstance(is_local, bool):
        violations.append("provider locality is unknown")
    elif not is_local:
        if forbidden.get("externalSend") or policy.get("allowExternalSend") is not True:
            violations.append("external send is not permitted by policy")
        if external_send_enabled is not True:
            violations.append("external send is disabled")
    if violations:
        return dict(status=BLOCKED, diagnostics=violations)

    required = policy.get("requiredObligationIds")
    obligations = policy.get('obligations')
    if not isinstance(obligations, list) or any(not isinstance(o, dict) or not isinstance(o.get('id'), str)
                                                or not o['id'].strip()
                                                for o in obligations):
        return dict(status=INCOMPLETE, diagnostics=['invalid obligation inventory'])
    declared = {item['id']: item for item in obligations}
    if len(declared) != len(obligations) or (isinstance(required, list) and
            (any(not isinstance(r, str) or not r.strip() for r in required) or len(set(required)) != len(required))):
        return dict(status=INCOMPLETE, diagnostics=['duplicate or invalid obligation identifiers'])
    if not isinstance(required, list):
        return dict(status=INCOMPLETE, diagnostics=["required obligation inventory is invalid"])
    problems = []
    if not required and policy.get("noRequiredChecks") is not True:
        problems.append("required obligation set is empty without an explicit no_required_checks")
    for rid in required or ():
        item = declared.get(rid)
        if item is None:
            problems.append(f"obligation {rid} is missing")
        elif item.get("applicability") == "not_applicable":
            if (not isinstance(item.get("justificationRef"), str) or not item["justificationRef"].strip()
                    or item.get("justificationApproved") is not True):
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


class PolicyApprovalAuthority:
    """Read-only approvals supplied by the trusted host configuration, never policy input.

    The host must authenticate reviewers and authorize their scope before
    constructing this authority. An empty authority grants no approvals.
    """
    def __init__(self, approvals=()):
        self._approvals = tuple(dict(a) for a in approvals if isinstance(a, dict))

    def verify(self, policy):
        if not isinstance(policy, dict) or not policy.get('projectRef') or not policy.get('revision'):
            return None
        for record in self._approvals:
            if (record.get('approved') is True and record.get('authorityRef') and record.get('approvalRef') and
                    record.get('policyDigest') == policy.get('policyDigest') and
                    record.get('reviewer') == policy.get('approvedBy') and
                    record.get('projectRef') == policy['projectRef'] and record.get('revision') == policy['revision']):
                return record['approvalRef']
        return None


def _authorize(verdict, policy, authority, project_ref):
    if verdict['status'] != READY:
        return verdict
    if not project_ref or policy.get('projectRef') != project_ref:
        return dict(status=UNAPPROVED, diagnostics=['policy project scope differs or is missing'])
    approval = authority.verify(policy) if isinstance(authority, PolicyApprovalAuthority) else None
    if not approval:
        return dict(status=UNAPPROVED, diagnostics=['trusted scoped policy approval unavailable'])
    return dict(verdict, approvalRef=approval)


def require_ai_policy(policy, task, adapter, external_send_enabled=False):
    """Resolve the configured adapter policy and deny dispatch without approval."""
    if policy is NO_GATE:
        policy = getattr(adapter, 'ai_policy', NO_GATE)
    if policy is NO_GATE:
        policy = None
    sensitivity = getattr(task, "sensitivity", None)
    if not isinstance(sensitivity, str) or not sensitivity.strip():
        raise PolicyNotReady(dict(status=INCOMPLETE, diagnostics=["task sensitivity is unknown"]))
    verdict = evaluate_policy(policy, provider_id=getattr(adapter, "provider_id", None), is_local=getattr(adapter, "is_local", None),
                              sensitivity=sensitivity, external_send_enabled=external_send_enabled)
    verdict = _authorize(verdict, policy, getattr(adapter, 'policy_approval_authority', None),
                         getattr(task, 'project_id', None))
    if verdict["status"] != READY:
        raise PolicyNotReady(verdict)
    return verdict


def gated_dispatch(policy, execute, *, provider_id, is_local, sensitivity, external_send_enabled=False,
                   approval_authority=None, project_ref=None):
    """Call execute() only when the policy is ready; otherwise return the gate verdict."""
    verdict = evaluate_policy(policy, provider_id=provider_id, is_local=is_local,
                              sensitivity=sensitivity, external_send_enabled=external_send_enabled)
    verdict = _authorize(verdict, policy, approval_authority, project_ref)
    if verdict["status"] != READY:
        return dict(verdict, dispatched=False, result=None)
    return dict(verdict, dispatched=True, result=execute())
