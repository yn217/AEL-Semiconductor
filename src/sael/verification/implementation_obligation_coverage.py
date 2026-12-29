"""Obligation-level implementation accounting from explicit reviewed evidence.

Inputs are already scoped to one snapshot/profile. A role is counted only when
its linked implementation has a current semantic confirmation. Independent
implementation approval and exclusions are supplied separately.
"""
from sael.verification.verification_impl_review import required_roles, coverage_metrics


def report(obligation_kinds, implementations, approved, excluded):
    """Union by obligation; never combine roles across different implementations
    unless each role independently has current evidence for that obligation.
    Unknown kinds remain incomplete.
    """
    expected = set(obligation_kinds)
    roles = {}
    for item in implementations:
        if not (item.get("current") is True and item.get("linked") is True
                and item.get("semanticMatch") is True):
            continue
        for oid in set(item.get("obligationIds", ())) & expected:
            roles.setdefault(oid, set()).add(item.get("role"))
    missing, implemented = {}, set()
    for oid, kind in obligation_kinds.items():
        try:
            needed = set(required_roles(kind))
        except KeyError:
            missing[oid] = None
            continue
        absent = needed - roles.get(oid, set())
        if absent:
            missing[oid] = sorted(absent)
        else:
            implemented.add(oid)
    # Approval cannot establish implementation without current required evidence.
    accepted = set(approved) & implemented
    result = coverage_metrics(expected, implemented, accepted, excluded)
    return dict(result, implemented=sorted(implemented), approved=sorted(accepted),
                missingRoles=missing, unknownKinds=sorted(k for k, v in missing.items() if v is None))
