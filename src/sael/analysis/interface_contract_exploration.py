"""Combination candidates for IP-to-IP interface contracts (doc 39 section 7.3).

Candidates are expanded from explicitly declared channel features only. Expected
values come only from supplied clauses; a missing clause yields "unknown". No
priority or rule is inferred from RTL or prose. Output is a review candidate,
not a verification result. The first variant of each category keeps the bare
category id; the other variants and pair orders get suffixed ids.
"""
import itertools
import re

CATEGORIES = {
    "valid_ready": ("valid", "ready"),
    "payload_change": ("valid", "ready", "payload"),
    "reset": ("reset",),
    "id": ("id",),
    "request_stall": ("valid", "ready"),
    "accept_next_request": ("valid", "ready"),
    "response_reset": ("response", "reset"),
    "multi_channel_order": ("ordering",),
}
VARIANTS = {
    "valid_ready": ("valid_and_ready", "valid_only", "ready_only", "neither"),
    "payload_change": ("stall_unchanged", "stall_changed", "accept_unchanged",
                       "accept_changed", "idle_unchanged", "idle_changed"),
    "reset": ("during_reset", "first_cycle_after_release", "valid_during_reset", "valid_after_release"),
    "id": ("same_id", "different_id", "reused_id"),
    "request_stall": ("request_stalled", "request_not_stalled", "no_request_stalled", "no_request_not_stalled"),
    "accept_next_request": ("next_request_same_edge", "next_request_next_edge", "next_request_later_edge",
                            "no_next_request"),
    "response_reset": ("response_before_reset", "response_after_reset", "response_same_edge_as_reset"),
    "multi_channel_order": ("single_channel",),
}
PAIR_ORDERS = ("simultaneous", "first_before_second", "second_before_first")
EXPECTATIONS = ("accept", "stability", "completion", "error")
_ID = re.compile(r"[A-Za-z0-9_.-]{1,128}")


def _check_id(value, what):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("Invalid " + what)
    return value


def _expectations(clauses):
    expectations = {}
    for kind in EXPECTATIONS:
        clause = clauses.get(kind)
        if clause and clause.get("value") is not None and clause.get("sourceAnchors"):
            expectations[kind] = dict(status="stated", value=clause["value"],
                                      sourceAnchors=list(clause["sourceAnchors"]))
        else:
            expectations[kind] = dict(status="unknown", value=None, sourceAnchors=[])
    return expectations


def _anchors(clauses):
    return sorted({a for kind in EXPECTATIONS for a in (clauses.get(kind) or {}).get("sourceAnchors", [])})


def _variant_clauses(category_clauses, variant, index):
    own = category_clauses.get(variant)
    if isinstance(own, dict):
        return own
    if index == 0:
        return {kind: clause for kind, clause in category_clauses.items() if kind in EXPECTATIONS}
    return {}


def explore(channels, profile, registrations=None, obligations=None,
            obligation_map=None, not_applicable=None, known_combinations=None, snapshot=None,
            pair_clauses=None):
    """channels: [{id, profile, snapshot?, features:[...], clauses:{category:{kind:{value,sourceAnchors}}}}].

    A category's kind clauses apply to its bare base candidate only; other variants take
    clauses keyed by variant name, and otherwise stay unknown.
    pair_clauses: {"A+B": {pairOrder: {kind: {value,sourceAnchors}}}} with A and B in ID order.

    registrations: {candidateId: combinationId} (docs 33-35 registration).
    obligations: set of known 09 obligation ids; obligation_map: {candidateId: [ids]}.
    not_applicable: {candidateId: {reason, sourceAnchors}}.
    known_combinations: when given, every registration target must be in this set.
    snapshot: every channel must declare the same snapshot.
    """
    registrations, obligation_map = registrations or {}, obligation_map or {}
    _check_id(profile, "profile")
    if snapshot is not None:
        _check_id(snapshot, "snapshot")
    known_combinations = None if known_combinations is None else set(known_combinations)
    if known_combinations is not None and any(
            ref not in known_combinations for ref in registrations.values()):
        raise ValueError("Registration refers to unknown combination")
    not_applicable, known = not_applicable or {}, set(obligations or ())
    seen, items, cids, unordered = set(), [], [], set()
    for channel in channels:
        cid = _check_id(channel["id"], "channel id")
        if cid in seen:
            raise ValueError("Duplicate channel")
        seen.add(cid)
        cids.append(cid)
        if channel.get("profile") != profile:
            raise ValueError("Channel profile differs from requested profile")
        if channel.get("snapshot") != snapshot:
            raise ValueError("Channel snapshot differs from requested snapshot")
        features = set(channel.get("features", ()))
        if "ordering" not in features:
            unordered.add(cid)
        for category, needs in CATEGORIES.items():
            missing = sorted(set(needs) - features)
            category_clauses = channel.get("clauses", {}).get(category, {})
            for index, variant in enumerate(VARIANTS[category]):
                candidate = cid + ":" + category + ("" if index == 0 else ":" + variant)
                clauses = _variant_clauses(category_clauses, variant, index)
                items.append(_item(candidate, cid, category, variant, missing, clauses, profile,
                                   snapshot, registrations, not_applicable, obligation_map, known))
    pair_clauses = pair_clauses or {}
    pairs = list(itertools.combinations(sorted(cids), 2))
    pair_ids = {first + "+" + second for first, second in pairs}
    if not isinstance(pair_clauses, dict) or set(pair_clauses) - pair_ids:
        raise ValueError("Pair clauses must use known channels in ID order")
    for clauses in pair_clauses.values():
        if not isinstance(clauses, dict) or set(clauses) - set(PAIR_ORDERS):
            raise ValueError("Unknown pair order in clauses")
    for first, second in pairs:
        pair = first + "+" + second
        missing = ["ordering"] if first in unordered or second in unordered else []
        for variant in PAIR_ORDERS:
            candidate = pair + ":multi_channel_order:" + variant
            clauses = pair_clauses.get(pair, {}).get(variant, {})
            items.append(_item(candidate, pair, "multi_channel_order", variant, missing, clauses, profile,
                               snapshot, registrations, not_applicable, obligation_map, known))
    unknown_keys = (set(registrations) | set(obligation_map) | set(not_applicable)) - {i["id"] for i in items}
    if unknown_keys:
        raise ValueError("Reference to unknown candidate: " + ", ".join(sorted(unknown_keys)))
    return items


def _item(candidate, cid, category, variant, missing, clauses, profile, snapshot,
          registrations, not_applicable, obligation_map, known):
    na = not_applicable.get(candidate)
    if na is not None:
        if (not isinstance(na, dict) or not isinstance(na.get("reason"), str) or not na["reason"].strip()
                or not isinstance(na.get("sourceAnchors"), list) or not na["sourceAnchors"]
                or not all(isinstance(a, str) and a.strip() for a in na["sourceAnchors"])):
            raise ValueError("Not-applicable requires reason and source anchors")
        if candidate in registrations:
            raise ValueError("Candidate cannot be both registered and not applicable")
        status = "not_applicable"
    elif missing:
        status = "unknown"
    elif candidate in registrations:
        status = "registered"
    else:
        status = "unexplored"
    mapped = list(obligation_map.get(candidate, ()))
    if any(ob not in known for ob in mapped):
        raise ValueError("Unknown obligation reference")
    return dict(
        id=candidate, channelId=cid, category=category, variant=variant, profile=profile, snapshot=snapshot,
        status=status, reviewState="unreviewed",
        missingFeatures=missing if status == "unknown" else [],
        notApplicable=dict(na) if na else None,
        combinationRef=registrations.get(candidate),
        obligationRefs=mapped, sourceAnchors=_anchors(clauses),
        expectations=_expectations(clauses), behaviorVerified=False)


def summarize(items):
    counts = dict.fromkeys(("unexplored", "registered", "not_applicable", "unknown"), 0)
    for item in items:
        counts[item["status"]] += 1
    return dict(counts=counts, total=len(items),
                unmapped=sorted(i["id"] for i in items
                                if i["status"] == "registered" and not i["obligationRefs"]),
                complete=False)
