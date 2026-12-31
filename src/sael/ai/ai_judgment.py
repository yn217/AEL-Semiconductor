"""GUI-019 core: AIJudgment contract checks, review gating, comparison and coverage.

Pure data logic with no provider calls and no writes to source, GitHub or approvals.
Structural validity, quote match, semantic support and human approval stay separate.
"""
import hashlib
import json

CONCLUSIONS = ("MATCH", "MISMATCH", "PARTIAL", "AMBIGUOUS", "CONFLICT",
               "INSUFFICIENT_EVIDENCE", "NOT_APPLICABLE_CANDIDATE")
VALIDATION_STATES = ("RECEIVED", "INVALID", "PARTIAL", "VALIDATED", "STALE")
REVIEW_STATES = ("UNREVIEWED", "APPROVED", "REJECTED", "HOLD", "REVISION_REQUESTED")
REQUIRED = ("judgmentId", "taskId", "attemptId", "passId", "targetIds", "snapshotId", "profileId",
            "instanceId", "inputManifestDigest", "conclusion", "claims", "evidence", "counterevidence",
            "assumptions", "unknowns", "searchScope", "frontier", "proposedActions")
CLAIM_REQUIRED = ("stableId", "field", "statement", "classification", "anchors")
SCOPE_FIELDS = ("taskId", "snapshotId", "profileId", "instanceId", "inputManifestDigest")


def digest(raw):
    return "sha256:" + hashlib.sha256(raw if isinstance(raw, bytes) else raw.encode("utf-8")).hexdigest()


def _error(errors, code, where=""):
    errors.append({"code": code, "where": where})



def citation_checks(items, sources):
    """Check literal citations without treating free-text notes as source evidence."""
    checks = []
    if not isinstance(items, list):
        return [dict(status="INVALID_COLLECTION")]
    for item in items:
        if not isinstance(item, dict) or "anchorId" not in item:
            checks.append(dict(status="UNVERIFIED_NOTE"))
            continue
        anchor, quote = item.get("anchorId"), item.get("quote")
        if not isinstance(anchor, str) or anchor not in sources:
            status = "ANCHOR_MISSING"
        elif not isinstance(quote, str) or not quote or quote not in sources[anchor]:
            status = "QUOTE_MISMATCH"
        else:
            status = "QUOTE_MATCHED"
        checks.append(dict(anchorId=anchor if isinstance(anchor, str) else None, status=status,
                           semanticSupport="UNREVIEWED"))
    return checks


def citations_valid(checks):
    return all(c["status"] in ("QUOTE_MATCHED", "UNVERIFIED_NOTE") for c in checks)

def validate(raw, expected, sources):
    """Check a raw answer. `expected` holds taskId/snapshotId/profileId/instanceId/inputManifestDigest/targetIds;
    `sources` maps anchorId -> source text. The raw text is never modified."""
    raw_digest = digest(raw)
    errors, claims_out = [], []
    result = {"rawArtifactDigest": raw_digest, "validationState": "INVALID", "humanReviewState": "UNREVIEWED",
              "errors": errors, "claims": claims_out, "warnings": [], "judgment": None,
              "displayConfidence": None, "reviewRole": expected.get("role")}
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        _error(errors, "INVALID_JSON")
        return result
    if not isinstance(data, dict):
        _error(errors, "NOT_OBJECT")
        return result
    for key in REQUIRED:
        if key not in data:
            _error(errors, "MISSING_FIELD", key)
    if errors:
        return result
    for key in ("judgmentId", "taskId", "attemptId", "passId", "snapshotId", "profileId",
                "instanceId", "inputManifestDigest"):
        if not isinstance(data[key], str) or not data[key].strip():
            _error(errors, "BAD_IDENTITY", key)
    targets = data["targetIds"]
    if (not isinstance(targets, list) or not targets or
            any(not isinstance(t, str) or not t.strip() for t in targets) or
            len(set(targets)) != len(targets)):
        _error(errors, "BAD_TARGET_IDS", "targetIds")
    for key in ("evidence", "counterevidence", "assumptions", "unknowns", "frontier", "proposedActions"):
        if not isinstance(data[key], list):
            _error(errors, "BAD_COLLECTION", key)
    if errors:
        return result
    if data["conclusion"] not in CONCLUSIONS:
        _error(errors, "BAD_CONCLUSION", "conclusion")
    if not isinstance(data["claims"], list) or not data["claims"]:
        _error(errors, "NO_CLAIMS", "claims")
    if errors:
        return result
    result["judgment"] = data
    if "confidence" in data:
        result["displayConfidence"] = {"value": data["confidence"], "label": "self-reported, not a probability"}
    result["citationChecks"] = {key: citation_checks(data[key], sources) for key in ("evidence", "counterevidence")}
    if any(not citations_valid(checks) for checks in result["citationChecks"].values()):
        result["warnings"].append("INVALID_GLOBAL_CITATION")
    stale = [k for k in SCOPE_FIELDS if data[k] != expected.get(k)]
    claim_errors = 0
    seen_ids = set()
    for i, claim in enumerate(data["claims"]):
        where = f"claims/{i}"
        missing = [k for k in CLAIM_REQUIRED if not isinstance(claim, dict) or k not in claim]
        if missing:
            _error(errors, "BAD_CLAIM", where)
            claim_errors += 1
            continue
        if (not isinstance(claim["stableId"], str) or not claim["stableId"] or
            claim["stableId"] in seen_ids or not isinstance(claim["anchors"], list) or
            any(not isinstance(anchor, dict) or not isinstance(anchor.get("anchorId"), str)
                or not isinstance(anchor.get("quote"), str) for anchor in claim["anchors"])):
            _error(errors, "BAD_CLAIM_ID_OR_ANCHORS", where)
            claim_errors += 1
            continue
        seen_ids.add(claim["stableId"])
        anchors = claim["anchors"]
        found = [a.get("anchorId") in sources for a in anchors if isinstance(a, dict)]
        quote = [isinstance(a, dict) and a.get("anchorId") in sources and bool(a.get("quote"))
                 and a["quote"] in sources[a["anchorId"]] for a in anchors]
        counter_checks = citation_checks(claim.get("counterevidence", []), sources)
        claims_out.append({"stableId": claim["stableId"], "claimIndex": i, "anchorExists": bool(found) and all(found),
                           "quoteMatches": bool(quote) and all(quote),
                           "semanticSupport": "UNREVIEWED", "humanApproval": "UNREVIEWED",
                           "counterevidence": claim.get("counterevidence") or [],
                           "counterevidenceChecks": counter_checks,
                           "citationsValid": citations_valid(counter_checks)})
        if not claims_out[-1]["citationsValid"]:
            _error(errors, "INVALID_COUNTEREVIDENCE_CITATION", where)
            claim_errors += 1
        elif not claims_out[-1]["anchorExists"]:
            _error(errors, "ANCHOR_MISSING", where)
            claim_errors += 1
        elif not claims_out[-1]["quoteMatches"]:
            _error(errors, "QUOTE_MISMATCH", where)
            claim_errors += 1
    if not any(c["status"] == "QUOTE_MATCHED" for c in result["citationChecks"]["counterevidence"]) and not any(
            check["status"] == "QUOTE_MATCHED" for c in claims_out for check in c["counterevidenceChecks"]):
        result["warnings"].append("COUNTEREVIDENCE_NOT_SEARCHED")
    if data["assumptions"]:
        result["warnings"].append("ASSUMPTIONS_UNAPPROVED")
    if data["unknowns"]:
        result["warnings"].append("UNKNOWNS_REMAIN")
    if stale:
        result["validationState"] = "STALE"
        result["staleFields"] = stale
    elif claim_errors == len(data["claims"]):
        result["validationState"] = "INVALID"
    elif claim_errors or "INVALID_GLOBAL_CITATION" in result["warnings"]:
        result["validationState"] = "PARTIAL"
    else:
        result["validationState"] = "VALIDATED"
    return result


def review(result, action, reason="", claim_ids=None):
    """Return a new human decision record. Only VALIDATED answers can be approved,
    and approval always names claims explicitly (no one-shot approval of the whole answer)."""
    if action not in REVIEW_STATES or action == "UNREVIEWED":
        raise ValueError("Unknown review action")
    if action == "APPROVED":
        if result["validationState"] not in ("VALIDATED", "PARTIAL"):
            raise ValueError("Answer is not approvable: " + result["validationState"])
        if not claim_ids:
            raise ValueError("Approval requires explicit claim selection")
        valid = {c["stableId"] for c in result["claims"] if c["anchorExists"] and c["quoteMatches"] and c.get("citationsValid", True)}
        if not set(claim_ids) <= valid:
            raise ValueError("Claim is not approvable")
    if action in ("REJECTED", "HOLD", "REVISION_REQUESTED") and not reason.strip():
        raise ValueError("Reason required")
    return {"judgmentDigest": result["rawArtifactDigest"], "humanReviewState": action, "reason": reason,
            "claimIds": sorted(claim_ids or []), "writesSource": False}


def coverage(expected_ids, results):
    """List returned and missing target IDs. A count of answers is not a coverage rate."""
    returned = set()
    for r in results:
        if r["judgment"] and r["validationState"] in ("VALIDATED", "PARTIAL"):
            returned |= set(r["judgment"]["targetIds"])
    return {"missing": sorted(set(expected_ids) - returned), "returned": sorted(returned & set(expected_ids)),
            "unexpected": sorted(returned - set(expected_ids))}


def claim_alignment(a, b):
    """Group possible claim correspondences by verified shared source anchors.

    Shared anchors suggest a comparison, never semantic equivalence. Connected
    components preserve one-to-many and many-to-many relationships.
    """
    nodes, anchors = {}, {}
    for side, result in enumerate((a, b)):
        for check in result['claims']:
            if not (check['anchorExists'] and check['quoteMatches'] and check.get('citationsValid', True)):
                continue
            cid = check['stableId']
            node = (side, cid)
            nodes[node] = node
            claim = result['judgment']['claims'][check['claimIndex']]
            for anchor in claim['anchors']:
                anchors.setdefault(anchor['anchorId'], [set(), set()])[side].add(node)

    def find(node):
        while nodes[node] != node:
            nodes[node] = nodes[nodes[node]]
            node = nodes[node]
        return node

    for left, right in anchors.values():
        if left and right:
            root = find(next(iter(left)))
            for node in left | right:
                nodes[find(node)] = root
    groups = {}
    for node in nodes:
        groups.setdefault(find(node), dict(a=[], b=[], sharedAnchors=[]))[('a', 'b')[node[0]]].append(node[1])
    for anchor, (left, right) in anchors.items():
        if left and right:
            groups[find(next(iter(left)))]['sharedAnchors'].append(anchor)
    result = []
    for group in groups.values():
        for field in ('a', 'b', 'sharedAnchors'):
            group[field].sort()
        na, nb = len(group['a']), len(group['b'])
        group['relation'] = ('A_ONLY' if not nb else 'B_ONLY' if not na else
                             'ONE_TO_ONE' if na == nb == 1 else 'ONE_TO_MANY' if na == 1 else
                             'MANY_TO_ONE' if nb == 1 else 'MANY_TO_MANY')
        group['semanticSupport'] = 'UNREVIEWED'
        result.append(group)
    return sorted(result, key=lambda g: (g['a'], g['b']))


def compare(a, b, *, merged=False):
    """Claim-level comparison of two answers. Agreement never confirms correctness and
    there is no majority decision; independence is UNKNOWN unless the inputs prove it."""
    if not merged and any(r.get('reviewRole') == 'independent_review' for r in (a, b)):
        raise ValueError('Independent review answers require explicit merge before comparison')
    if any(not isinstance(r.get("judgment"), dict) or
           r.get("validationState") not in ("VALIDATED", "PARTIAL") for r in (a, b)):
        return {"comparable": False, "scopeDifferences": [], "conclusionsAgree": None,
                "onlyA": [], "onlyB": [], "claimDifferences": [], "independence": "UNKNOWN",
                "confirmed": False, "autoApproved": False, "reason": "INVALID_OR_STALE_ANSWER"}
    ja, jb = a["judgment"], b["judgment"]
    scope_fields = ("snapshotId", "profileId", "instanceId", "inputManifestDigest", "targetIds")
    scope_diff = [k for k in scope_fields if ja.get(k) != jb.get(k)]
    if scope_diff:
        return {"comparable": False, "scopeDifferences": scope_diff, "conclusionsAgree": None,
                "onlyA": [], "onlyB": [], "claimDifferences": [], "independence": "UNKNOWN",
                "confirmed": False, "autoApproved": False}
    def comparable_claims(result):
        return {c["stableId"]: result["judgment"]["claims"][c["claimIndex"]]
                for c in result["claims"] if c["anchorExists"] and c["quoteMatches"] and c.get("citationsValid", True)}
    ca, cb = comparable_claims(a), comparable_claims(b)
    fields = ("field", "statement", "classification", "anchors", "counterevidence", "conditions")
    differences = []
    for cid in sorted(ca.keys() & cb.keys()):
        changed = {k: {"a": ca[cid].get(k), "b": cb[cid].get(k)}
                   for k in fields if ca[cid].get(k) != cb[cid].get(k)}
        if changed:
            differences.append({"stableId": cid, "fields": changed})
    ids_a, ids_b = set(ca), set(cb)
    independence = "UNKNOWN"
    if ja["passId"] == jb["passId"] or ja.get("adapter") == jb.get("adapter") and ja.get("model") == jb.get("model") \
            and ja.get("adapter") is not None:
        independence = "NOT_INDEPENDENT_SAME_SOURCE"
    return {"comparable": True, "scopeDifferences": [], "claimDifferences": differences,
            "claimAlignment": claim_alignment(a, b),
            "conclusionsAgree": ja["conclusion"] == jb["conclusion"], "onlyA": sorted(ids_a - ids_b),
            "onlyB": sorted(ids_b - ids_a), "independence": independence,
            "confirmed": False, "autoApproved": False}


def partial_adoption(result, claim_ids):
    """Build a draft from selected claims only; the draft is never committed here."""
    if result.get("validationState") not in ("VALIDATED", "PARTIAL") or not result.get("judgment"):
        raise ValueError("Only validated answers can be used for a draft")
    eligible = {c["stableId"] for c in result["claims"] if c["anchorExists"] and c["quoteMatches"] and c.get("citationsValid", True)}
    if not set(claim_ids) <= eligible:
        raise ValueError("Claim evidence does not match")
    requested = set(claim_ids)
    chosen = {c["stableId"]: result["judgment"]["claims"][c["claimIndex"]]
              for c in result["claims"] if c["stableId"] in requested and c["anchorExists"] and c["quoteMatches"] and c.get("citationsValid", True)}
    if not chosen or set(chosen) != requested:
        raise ValueError("Unknown or empty claim selection")
    return {"kind": "draft", "committed": False, "sourceDigest": result["rawArtifactDigest"],
            "claims": list(chosen.values())}
