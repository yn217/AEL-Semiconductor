"""GUI-021 group review model: eligibility, preview digest, atomic commit, audit sampling, counts.

Pure functions. Persistent callers must serialize writes. Viewing, AI agreement and
representative-item confirmation never approve anything.
"""
import hashlib
import json
import random

CRITICAL = ("P0", "P1")
EQUIVALENCE_FIELDS = ("kind", "semantics", "guardEffect", "exceptions", "priority", "timing", "scope",
                      "instance", "parameters", "clockReset", "evidenceDigest", "targetVersion")
BLOCKING_FLAGS = ("ambiguous", "contradictory", "insufficientEvidence", "unanalyzed", "stale")


class GroupConflict(ValueError):
    """Targets or the preview changed since the preview was issued."""


class GroupRejected(ValueError):
    """The commit is not permitted; nothing was changed."""


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def ineligible_reasons(ob):
    reasons = []
    if ob.get("severity") in CRITICAL:
        reasons.append("critical")
    for flag in BLOCKING_FLAGS:
        if ob.get(flag):
            reasons.append(flag)
    if ob.get("equivalence") != "proven":
        reasons.append("equivalenceUnknown")
    if ob.get("status") not in ("unreviewed", "inReview"):
        reasons.append("status:" + str(ob.get("status")))
    return reasons


def group_candidates(obligations):
    """Group only items whose every equivalence field matches; same text or signal alone is not enough."""
    groups, excluded = {}, {}
    for ob in obligations:
        reasons = ineligible_reasons(ob)
        if reasons:
            excluded[ob["id"]] = reasons
            continue
        key = _digest([ob.get(f) for f in EQUIVALENCE_FIELDS])
        groups.setdefault(key, []).append(ob["id"])
    candidates = [{"key": k, "ids": sorted(v)} for k, v in groups.items() if len(v) > 1]
    for k, v in groups.items():
        if len(v) == 1:
            excluded[v[0]] = ["noEquivalentPeer"]
    return {"candidates": sorted(candidates, key=lambda g: g["ids"]), "excluded": excluded}


def preview(obligations, ids, common_evidence):
    """Fix the full ID set and each target digest; a differing set must be re-previewed."""
    by_id = {o["id"]: o for o in obligations}
    ids = sorted(set(ids))
    missing = [i for i in ids if i not in by_id]
    if missing:
        raise GroupRejected("unknown targets: " + ",".join(missing))
    bad = {i: ineligible_reasons(by_id[i]) for i in ids if ineligible_reasons(by_id[i])}
    if bad:
        raise GroupRejected("ineligible targets: " + json.dumps(bad, sort_keys=True))
    keys = {_digest([by_id[i].get(f) for f in EQUIVALENCE_FIELDS]) for i in ids}
    if len(keys) != 1:
        raise GroupRejected("targets are not equivalent")
    targets = {i: by_id[i]["digest"] for i in ids}
    return {"ids": ids, "count": len(ids), "targetDigests": targets,
            "commonEvidence": sorted(common_evidence),
            "digest": _digest({"t": targets, "e": sorted(common_evidence)})}


def commit_group(store, obligations, pv, *, decision, reviewer, role, reviewer_kind="human",
                 confirmed_common=False, confirmed_targets=(), allowed_roles=("approver",),
                 assignees=None, allow_self_approval=False, now):
    """Atomically record one decision per target in store['decisions']; any failure changes nothing."""
    if reviewer_kind != "human" and decision == "approve":
        raise GroupRejected("only a human may approve")
    if role not in allowed_roles:
        raise GroupRejected("role lacks approval authority")
    if not confirmed_common:
        raise GroupRejected("common evidence not confirmed")
    if set(confirmed_targets) != set(pv["ids"]):
        raise GroupRejected("every target eligibility must be confirmed")
    if not pv["commonEvidence"]:
        raise GroupRejected("common evidence required")
    by_id = {o["id"]: o for o in obligations}
    for i in pv["ids"]:
        ob = by_id.get(i)
        if ob is None or ob["digest"] != pv["targetDigests"][i]:
            raise GroupConflict("target changed: " + i)
        if ineligible_reasons(ob):
            raise GroupConflict("target no longer eligible: " + i)
        if not allow_self_approval and reviewer in (ob.get("authors") or ()):
            raise GroupRejected("self approval not allowed: " + i)
    if pv["digest"] != preview(obligations, pv["ids"], pv["commonEvidence"])["digest"]:
        raise GroupConflict("preview digest mismatch")
    records = [{"decisionId": "d-%s-%d" % (i, len(store["decisions"]) + n), "obligationId": i,
                "reviewerId": reviewer, "role": role, "decision": decision,
                "targetDigest": pv["targetDigests"][i], "evidenceDigest": pv["digest"], "time": now,
                "previous": store.get("latest", {}).get(i)} for n, i in enumerate(pv["ids"])]
    new_latest = dict(store.get("latest", {}))
    new_latest.update({r["obligationId"]: r["decisionId"] for r in records})
    store["decisions"] = store["decisions"] + records
    store["latest"] = new_latest
    return records


def audit_sample(population_ids, size, seed, method="random"):
    """Reproducible sample; only the sampled IDs may be judged, the rest stay unapproved."""
    ids = sorted(population_ids)
    if not 0 < size <= len(ids):
        raise ValueError("invalid sample size")
    sample = sorted(random.Random("%s:%s:%s" % (method, seed, _digest(ids))).sample(ids, size))
    sampled = set(sample)
    return {"method": method, "seed": seed, "population": ids, "sample": sample,
            "unsampled": [i for i in ids if i not in sampled], "approvedByAudit": []}


def counts(expected_ids, approved_ids, excluded_ids, decided_ids):
    """E, V, A, X and remaining E-(A∪X); rejected/held decisions are valid but not approved."""
    e, a, x = set(expected_ids), set(approved_ids) & set(expected_ids), set(excluded_ids) & set(expected_ids)
    v = set(decided_ids) & e
    return {"E": len(e), "V": len(v), "A": len(a), "X": len(x), "remaining": len(e - (a | x)),
            "approvalRate": (len(a) / len(e)) if e else None, "processedRate": (len(v) / len(e)) if e else None}
