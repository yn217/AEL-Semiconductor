"""EXT-155 audit ledger: adopt keyed responses and project the gate; pending keys and raw failures stay separate."""
import json

RESULTS = {"pass", "fail", "unknown", "unsupported", "waived", "na", "not_run"}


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
        elif r["key"] in adopted:
            rejected.append((r["key"], "AUD-E08 duplicate_key"))
        elif r.get("result") not in RESULTS:
            rejected.append((r["key"], "AUD-E10 invalid_result"))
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
    """inp: {inventory, knownTotal, emptyApproved, items|itemRanges}. Duplicate keys count once (first wins)."""
    seen, items = set(), []
    for it in expand_items(inp):
        if it["key"] not in seen:
            seen.add(it["key"])
            items.append(it)
    pending, raw, violations, waived, closed_na = [], 0, [], [], 0
    for it in items:
        res = it.get("result")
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
    if not items:
        empty_ok = inp.get("emptyApproved") is True and inp.get("knownTotal") == 0
        if empty_ok:
            pending_state, all_na = False, True
        else:
            pending_state, all_na = True, False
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
                pendingKeys=pending, rawFailures=raw, confirmedViolationKeys=violations, waivedFailureKeys=waived)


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
