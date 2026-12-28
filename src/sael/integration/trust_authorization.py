"""Compose docs/97 §8.1 trust decisions without treating a session as identity.

Classification rules are supplied by the local policy owner. An unknown rule
never grants access. Network policy currently declares only none or loopback.
"""
from datetime import datetime, timezone
import ipaddress
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit

from . import security_confidentiality as security


def _loopback_destination(destination):
    if not isinstance(destination, str):
        return False
    try:
        url = urlsplit(destination)
        if url.scheme not in ('http', 'https') or not url.hostname or url.username is not None or url.password is not None:
            return False
        _ = url.port  # Reject malformed ports.
        return url.hostname.lower() == 'localhost' or ipaddress.ip_address(url.hostname).is_loopback
    except ValueError:
        return False


def authorize(boundaries, zone, policy, operation, *, session_ref, session_scope, path=None, artifact_id=None,
              write_kind=None, destination=None, classification=None, classification_rules=None,
              deployment='single_local', at=None):
    """Return a decision and scope-digest audit event. No writes or network access.

    session_ref is an opaque non-secret reference, never the session token.
    classification_rules maps a policy name to a trusted (classification, operation)
    callback returning a Decision. Missing rules leave the decision unknown.
    """
    boundaries = list(boundaries)
    scope = dict(zone=zone, operation=operation, path=str(path) if path is not None else None,
                 artifactId=artifact_id, writeKind=write_kind, destination=destination,
                 classification=classification, deployment=deployment)

    def finish(decision):
        event = security.make_audit_event(at or datetime.now(timezone.utc).isoformat(),
                                          session_ref or 'unidentified', operation, scope, decision)
        return dict(decision=decision, audit=event, identityVerified=False)

    def stop(state, reason):
        return finish(security.Decision(state, reason))

    if (not isinstance(policy, security.AccessPolicy) or not isinstance(session_ref, str) or not session_ref.strip()
            or not session_scope or policy.sessionScope != session_scope):
        return stop(security.UNKNOWN, 'session scope missing or mismatched')
    if security.check_zone_separation(boundaries) or len({b.id for b in boundaries}) != len(boundaries):
        return stop(security.UNKNOWN, 'trust boundaries not separated')
    boundary = next((b for b in boundaries if b.zone == zone), None)
    if boundary is None:
        return stop(security.UNKNOWN, 'zone not declared')
    if operation == 'write' and not write_kind:
        return stop(security.UNKNOWN, 'write kind missing')
    if zone == 'external_provider' and operation == 'send' and destination is None:
        return stop(security.UNKNOWN, 'network destination missing')
    decision = security.evaluate_operation(boundary, policy, operation, write_kind=write_kind,
                                           network=destination is not None, deployment=deployment)
    if decision.decision != security.ALLOW:
        return finish(decision)
    if path is not None:
        try:
            target = Path(path)
        except TypeError:
            return stop(security.UNKNOWN, 'path type unknown')
        if not target.is_absolute():
            if PureWindowsPath(str(path)).anchor or len(boundary.allowedRoots) != 1:
                return stop(security.UNKNOWN, 'relative path root is ambiguous')
            try:
                target = security.check_relative_path(boundary.allowedRoots[0], str(path))
            except ValueError:
                return stop(security.DENY, 'unsafe relative path')
        decision = security.evaluate_path(boundary, target)
        if decision.decision != security.ALLOW:
            return finish(decision)
    if artifact_id is not None:
        decision = security.evaluate_artifact(policy, artifact_id)
        if decision.decision != security.ALLOW:
            return finish(decision)
    if destination is not None and not _loopback_destination(destination):
        return stop(security.DENY, 'destination is outside loopback policy')
    rule = (classification_rules or {}).get(boundary.classificationPolicy)
    if not boundary.classificationPolicy or not callable(rule) or classification is None:
        return stop(security.UNKNOWN, 'classification policy or classification unknown')
    try:
        decision = rule(classification, operation)
    except Exception:
        return stop(security.UNKNOWN, 'classification policy evaluation failed')
    if not isinstance(decision, security.Decision) or decision.decision not in (security.ALLOW, security.DENY, security.UNKNOWN):
        return stop(security.UNKNOWN, 'classification decision unknown')
    return finish(decision)
