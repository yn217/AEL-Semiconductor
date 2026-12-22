"""Resource ownership evaluation (docs/resource-ownership-contract.md, EXT-115 candidate). Library only: no
schema/OpenAPI type. Covers synthetic exclusive single-edge evaluation and same/different-resource classification.
Shared/counted/reservation/transfer/reset/generation are not implemented. Missing evidence yields "hold", never a guess.
"""

POLICIES = ("pre_free_only", "release_then_acquire", "explicit_other", "unspecified")


def exclusive_edge(pre, release, acquire, policy):
    """One edge on an exclusive resource. Returns dict(status, owner, reason); status in ok/violation/unknown.
    Release needs a matching holder; acquire needs pre-free, or same-edge release only under release_then_acquire."""
    if policy not in POLICIES:
        raise ValueError(f"unknown policy {policy!r}")
    if release is not None and release != pre:
        return dict(status="violation", owner=pre, reason="release by non-holder" if pre is not None else "release of free resource")
    if acquire is None:
        return dict(status="ok", owner=None if release is not None else pre, reason="")
    if pre is None:
        return dict(status="ok", owner=acquire, reason="")
    if release is None:
        return dict(status="violation", owner=pre, reason="acquire while held")
    if policy == "release_then_acquire":
        return dict(status="ok", owner=acquire, reason="")
    if policy == "pre_free_only":
        return dict(status="violation", owner=pre, reason="same-edge reuse not allowed")
    return dict(status="unknown", owner=None, reason=f"policy {policy} gives no same-edge rule")


def classify_pair(a, b):
    """Classify two events {resourceKey, ownerKey, time, evidenceRef}: collision / parallel / hold / same_owner.
    Any verdict needs resourceKey, ownerKey, time and evidenceRef on both events; otherwise hold."""
    for event in (a, b):
        missing = [k for k in ("resourceKey", "ownerKey", "time", "evidenceRef") if event.get(k) in (None, "")]
        if missing:
            return dict(status="hold", reason="missing " + ",".join(missing))
    if a["time"] != b["time"]:
        return dict(status="parallel", reason="different time")
    if list(a["resourceKey"]) != list(b["resourceKey"]):
        return dict(status="parallel", reason="different resource")
    if a["ownerKey"] == b["ownerKey"]:
        return dict(status="same_owner", reason="same resource, same owner")
    return dict(status="collision", reason="same resource, same time, different owners")
