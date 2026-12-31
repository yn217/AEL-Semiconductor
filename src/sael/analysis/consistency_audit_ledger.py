"""EXT-155 audit ledger: adopt keyed responses and project the gate; pending keys and raw failures stay separate."""
import json

RESULTS = {"pass", "fail", "unknown", "unsupported", "waived", "na", "not_run"}


def merge_conflict(a, b):
    """Keep confirmed evidence intact when a later response is unconfirmed."""
    confirmed = lambda r: all(r.get(k) is True for k in ("fresh", "evidence", "review"))
    candidates = [r for r in (a, b) if confirmed(r)]
    if candidates:
        chosen = next((r for r in candidates if r.get("result") == "fail"), candidates[0])
        merged = dict(chosen)
    else:
        merged = dict(a, result="unknown", fresh=False, evidence=False, review=False)
        merged.pop("waiver", None)
        merged.pop("naApproved", None)
    merged["responseConflictPending"] = (a.get("responseConflictPending", False) or
        b.get("responseConflictPending", False) or not confirmed(a) or not confirmed(b) or
        a.get("result") != b.get("result"))
    return merged


def adopt_responses(plan, responses):
    """Adopt only responses matching plan digest, current attempt and input digest; first per key wins."""
    adopted, rejected = {}, []
    for r in responses:
        item = plan["items"].get(r.get("key"))
        if item is None:
            rejected.append((r.get("key"), "AUD-E07 unknown_key"))
        elif r.get("planDigest") != plan["digest"]:
            rejected.append((r["key"], "AUD-E03 snapshot_mismatch"))
        elif r.get("attempt") != item["attempt"] or r.get("inputDigest") != item["inputDigest"]:
            rejected.append((r["key"], "AUD-E09 stale_attempt"))
        elif r.get("result") not in RESULTS:
            rejected.append((r["key"], "AUD-E10 invalid_result"))
        elif r["key"] in adopted:
            rejected.append((r["key"], "AUD-E08 duplicate_key"))
            if r != adopted[r["key"]]:
                adopted[r["key"]] = merge_conflict(adopted[r["key"]], r)
        else:
            adopted[r["key"]] = r
    return adopted, rejected


def expand_items(inp):
    items = list(inp.get("items", []))
    for rng in inp.get("itemRanges", []):
        for n in range(rng["first"], rng["last"] + 1):
            items.append(dict(rng["fields"], key=f"{rng['prefix']}{n:0{rng['digits']}d}"))
    return items


def gate(inp):
    """inp: {inventory, knownTotal, emptyApproved, items|itemRanges}. Identical duplicate keys count once; conflicting ones merge."""
    by_key = {}
    for it in expand_items(inp):
        prev = by_key.get(it["key"])
        by_key[it["key"]] = it if prev is None or prev == it else merge_conflict(prev, it)
    items = list(by_key.values())
    pending, raw, violations, waived, closed_na = [], 0, [], [], 0
    for it in items:
        res = it.get("result")
        if it.get("responseConflictPending"):
            pending.append(it["key"])
        if not it.get("fresh") or not it.get("evidence") or not it.get("review"):
            pending.append(it["key"])
        elif res == "pass":
            continue
        elif res == "fail":
            raw += 1
            if it.get("waiver") == "current_approved":
                waived.append(it["key"])
            else:
                violations.append(it["key"])
        elif res == "na" and it.get("naApproved") is True:
            closed_na += 1
        else:
            pending.append(it["key"])
    warnings = []
    if not items:
        empty_ok = inp.get("emptyApproved") is True and inp.get("knownTotal") == 0 and inp.get("inventory") == "closed"
        pending_state, all_na = not empty_ok, empty_ok
        if not empty_ok:
            warnings.append("no_targets")
    else:
        known = inp.get("knownTotal")
        pending_state = bool(pending) or inp.get("inventory") != "closed" or known is None or known != len(items)
        all_na = closed_na == len(items)
    if violations:
        conformance = "nonconforming"
    elif pending_state:
        conformance = "indeterminate"
    elif all_na:
        conformance = "not_applicable"
    elif waived:
        conformance = "qualified"
    else:
        conformance = "scoped_conformant"
    return dict(completion="partial" if pending_state else "complete", conformance=conformance,
                pendingKeys=list(dict.fromkeys(pending)), rawFailures=raw, confirmedViolationKeys=violations, waivedFailureKeys=waived,
                warnings=warnings)


def aggregate(plan, responses):
    adopted, rejected = adopt_responses(plan, responses)
    items = []
    for key in plan["items"]:
        r = adopted.get(key, {})
        items.append(dict(r, key=key, result=r.get("result", "not_run"), fresh=r.get("fresh") is True,
                          evidence=r.get("evidence") is True, review=r.get("review") is True))
    out = gate(dict(inventory="closed", knownTotal=len(items), emptyApproved=False, items=items))
    out.update(knownTotal=len(items), processed=len(adopted), requeue=out["pendingKeys"], rejected=rejected)
    return out


if __name__ == "__main__":
    import sys
    vec = json.load(open(sys.argv[1], encoding="utf8"))
    for case in vec["cases"]:
        print(case["id"], json.dumps(gate(case["input"])))
