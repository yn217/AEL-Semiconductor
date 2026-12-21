"""Transaction ordering judgment (docs/51 section 9.2, GUI feed for 9.4).

Draft contract: the formal schema/API is pending contract review. Rules the
contract does not state yield "unknown" instead of a guessed verdict.
"""
ORDER = {"in-order", "free"}


def _rule(contract, scope):
    for r in contract.get("orderingRules") or []:
        if r.get("scope") == scope and r.get("relation") in ORDER:
            return r["relation"]
    return None


def analyze(contract, events):
    """Return per-ID timelines, outstanding counts, findings and unknowns."""
    same, diff = _rule(contract, "same-id"), _rule(contract, "different-id")
    reset_rule = contract.get("resetRule")
    limit = contract.get("outstandingLimit")
    simul = contract.get("simultaneousRule")
    insts, open_, timeline, findings, outstanding = [], [], {}, [], []
    epoch, last_done = {}, {}
    n_accept = 0

    def find(kind, ev, why, **extra):
        findings.append({"kind": kind, "seq": ev.get("seq"), "id": ev.get("id"),
                         "reason": why, **extra})

    evs = list(events)
    for i, ev in enumerate(evs):
        kind, tid = ev.get("kind"), ev.get("id")
        timeline.setdefault(tid, []).append({"seq": ev.get("seq"), "kind": kind})
        if kind == "accept":
            n_accept += 1
            e = epoch.get(tid, 0)
            if any(t["id"] == tid for t in open_) and same is None:
                find("unknown", ev, "same-id multiple in-flight not defined")
            t = {"transactionKey": f"{tid}#{e}.{n_accept}", "id": tid, "epoch": e,
                 "acceptSequence": n_accept, "events": [ev.get("seq")], "status": "open"}
            insts.append(t)
            open_.append(t)
            if limit is not None and len(open_) > limit:
                find("outstanding-exceeded", ev, f"outstanding {len(open_)} > limit {limit}")
        elif kind in ("complete", "response"):
            mine = [t for t in open_ if t["id"] == tid]
            if not mine:
                if any(t["id"] == tid and t["status"] == "flushed" for t in insts):
                    find("stale-response-after-flush", ev, "response to a flushed transaction")
                elif tid in last_done:
                    find("duplicate-response", ev, "ID already completed")
                else:
                    find("extra-response", ev, "no open transaction for ID")
            else:
                target = mine[0]
                want = ev.get("acceptSequence")
                if want is not None:
                    target = next((t for t in mine if t["acceptSequence"] == want), None)
                if target is None:
                    find("extra-response", ev, "acceptSequence not open")
                else:
                    if target is not mine[0]:
                        if same == "in-order":
                            find("same-id-order-violation", ev,
                                 "same-ID completion out of accept order")
                        elif same is None:
                            find("unknown", ev, "same-ID ordering rule not defined")
                    elif target is not open_[0]:
                        if diff == "in-order":
                            find("different-id-order-violation", ev,
                                 "different-ID completion out of accept order")
                        elif diff is None:
                            find("unknown", ev, "different-ID ordering rule not defined")
                    target["status"] = "done"
                    target["events"].append(ev.get("seq"))
                    open_.remove(target)
                    last_done[tid] = target
                    epoch[tid] = target["epoch"] + 1
        elif kind == "reset":
            for t in list(open_):
                if reset_rule == "retain":
                    continue
                if reset_rule == "flush":
                    t["status"] = "flushed"
                else:
                    t["status"] = "unknown"
                    find("unknown", ev, "reset handling of open transactions not defined",
                         transactionKey=t["transactionKey"])
                open_.remove(t)
        else:
            find("unknown", ev, f"unrecognised event kind {kind!r}")
        nxt = evs[i + 1] if i + 1 < len(evs) else None
        tied = (nxt is not None and nxt.get("seq") == ev.get("seq")
                and {kind, nxt.get("kind")} == {"accept", "complete"})
        known = not (tied and simul is None)
        if not known:
            find("unknown", ev, "simultaneous accept/complete outstanding rule not defined")
        outstanding.append({"seq": ev.get("seq"), "count": len(open_), "known": known})
    return {"snapshot": contract.get("snapshot"), "profile": contract.get("profile"),
            "timeline": timeline, "instances": insts,
            "outstandingSet": [t["transactionKey"] for t in open_],
            "outstanding": outstanding, "findings": findings}
