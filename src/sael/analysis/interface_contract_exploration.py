"""Combination candidates for IP-to-IP interface contracts (doc 39 section 7.3).

Candidates are listed from explicitly declared channel features only. Expected
values come only from supplied clauses; a missing clause yields "unknown". No
priority or rule is inferred from RTL or prose. Output is a review candidate,
not a verification result.
"""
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
EXPECTATIONS = ("accept", "stability", "completion", "error")
_ID = re.compile(r"[A-Za-z0-9_.-]{1,128}")


def _check_id(value, what):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("Invalid " + what)
    return value


def explore(channels, profile, registrations=None, obligations=None,
            obligation_map=None, not_applicable=None, known_combinations=None):
    """channels: [{id, profile, features:[...], clauses:{category:{kind:{value,sourceAnchors}}}}].

    registrations: {candidateId: combinationId} (docs 33-35 registration).
    obligations: set of known 09 obligation ids; obligation_map: {candidateId: [ids]}.
    not_applicable: {candidateId: {reason, sourceAnchors}}.
    known_combinations: when given, every registration target must be in this set.
    """
    registrations, obligation_map = registrations or {}, obligation_map or {}
    _check_id(profile, "profile")
    known_combinations = None if known_combinations is None else set(known_combinations)
    if known_combinations is not None and any(
            ref not in known_combinations for ref in registrations.values()):
        raise ValueError("Registration refers to unknown combination")
    not_applicable, known = not_applicable or {}, set(obligations or ())
    seen, items = set(), []
    for channel in channels:
        cid = _check_id(channel["id"], "channel id")
        if cid in seen:
            raise ValueError("Duplicate channel")
        seen.add(cid)
        if channel.get("profile") != profile:
            raise ValueError("Channel profile differs from requested profile")
        features = set(channel.get("features", ()))
        for category, needs in CATEGORIES.items():
            candidate = cid + ":" + category
            missing = sorted(set(needs) - features)
            clauses = channel.get("clauses", {}).get(category, {})
            expectations = {}
            for kind in EXPECTATIONS:
                clause = clauses.get(kind)
                if clause and clause.get("value") is not None and clause.get("sourceAnchors"):
                    expectations[kind] = dict(status="stated", value=clause["value"],
                                              sourceAnchors=list(clause["sourceAnchors"]))
                else:
                    expectations[kind] = dict(status="unknown", value=None, sourceAnchors=[])
            na = not_applicable.get(candidate)
            if na is not None:
                if not na.get("reason") or not na.get("sourceAnchors"):
                    raise ValueError("Not-applicable requires reason and source anchors")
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
            items.append(dict(
                id=candidate, channelId=cid, category=category, status=status,
                missingFeatures=missing if status == "unknown" else [],
                notApplicable=dict(na) if na else None,
                combinationRef=registrations.get(candidate),
                obligationRefs=mapped, expectations=expectations,
                behaviorVerified=False))
    unknown_keys = (set(registrations) | set(obligation_map) | set(not_applicable)) - {i["id"] for i in items}
    if unknown_keys:
        raise ValueError("Reference to unknown candidate: " + ", ".join(sorted(unknown_keys)))
    return items


def summarize(items):
    counts = dict.fromkeys(("unexplored", "registered", "not_applicable", "unknown"), 0)
    for item in items:
        counts[item["status"]] += 1
    return dict(counts=counts, total=len(items),
                unmapped=sorted(i["id"] for i in items
                                if i["status"] == "registered" and not i["obligationRefs"]),
                complete=False)
