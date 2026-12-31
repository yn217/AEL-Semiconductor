"""Core analysis of transaction identity/ordering rules (docs/51 section 9.2, proposal stage).

Judgements are structural over a supplied event list. Findings are 'violation',
'legal' or 'unknown'; anything the contract does not state is 'unknown' and never
guessed. This does not establish behavioral correctness of an RTL or a testbench.
"""
import re
from itertools import groupby

_RANK = {"reset": 0, "accept": 1, "complete": 2, "abort": 3, "unknown": 4}
_RELATIONS = {"in_order", "free"}
_RESET_RULES = {"flush", "retain", "resend"}
_RETRY_RULES = {"same_identity", "new_identity"}
_MEASURES = {"settled", "accept_first"}


def _rule(contract, scope):
    matches = [r for r in contract.get("orderingRules") or [] if r.get("scope") == scope]
    if any(r.get("relation") not in _RELATIONS for r in matches):
        raise ValueError("Invalid ordering relation")
    # Multiple declarations have no defined precedence.
    return matches[0] if len(matches) == 1 else None


def _validate(contract, events):
    for key in ("acceptEvent",):
        if not isinstance(contract.get(key), str):
            raise ValueError("Contract requires " + key)
    if not isinstance(contract.get("responseEvent") or contract.get("completionEvent"), str):
        raise ValueError("Contract requires completionEvent or responseEvent")
    done = contract.get("responseEvent") or contract.get("completionEvent")
    if not contract["acceptEvent"] or not done or len({contract["acceptEvent"], done, "reset"}) != 3:
        raise ValueError("Accept, completion and reset event names must be distinct")
    if not isinstance(contract.get("orderingRules", []), list) or any(
            not isinstance(r, dict) for r in contract.get("orderingRules") or []):
        raise ValueError("orderingRules must be a list of objects")
    for key, allowed in (("resetRule", _RESET_RULES), ("retryRule", _RETRY_RULES),
                         ("outstandingMeasure", _MEASURES)):
        if contract.get(key) is not None and contract[key] not in allowed:
            raise ValueError("Invalid " + key)
    limit = contract.get("outstandingLimit")
    if limit is not None and (type(limit) is not int or limit < 0):
        raise ValueError("Invalid outstandingLimit")
    last = -1
    for event in events:
        if not isinstance(event.get("kind"), str):
            raise ValueError("Event kind required")
        if type(event.get("time")) is not int or event["time"] < 0 or event["time"] < last:
            raise ValueError("Event times must be non-negative and non-decreasing")
        last = event["time"]
        if event["kind"] != "reset" and not isinstance(event.get("id"), str):
            raise ValueError("Event id required")


def analyze_ordering(contract, events, observation_complete=False):
    """Return instances, findings and outstanding samples; the Core is the only judge."""
    _validate(contract, events)
    accept_kind = contract["acceptEvent"]
    done_kind = contract.get("responseEvent") or contract["completionEvent"]
    kinds = {accept_kind: "accept", done_kind: "complete", "reset": "reset"}
    kinds.setdefault("abort", "abort")
    seq = [(e["time"], _RANK[kinds.get(e["kind"], "unknown")], i, e) for i, e in enumerate(events)]
    seq.sort(key=lambda t: t[:3])
    reset_rule, retry_rule = contract.get("resetRule"), contract.get("retryRule")
    same_rule, diff_rule = _rule(contract, "same_id"), _rule(contract, "different_id")
    findings, instances, samples = [], [], []
    outstanding, limbo, unresolved_retry = [], [], set()
    epoch = accept_seq = 0
    ambiguous_boundary = False

    def find(code, status, **extra):
        if ambiguous_boundary and status in ("legal", "violation"):
            status = "unknown"
            extra["reason"] = "state after simultaneous reset is not specified"
        findings.append(dict(code=code, status=status, **extra))

    def rule_status(rule, violating):
        if rule is None:
            return "unknown"
        if rule.get("exceptions"):
            return "unknown"
        return "violation" if rule["relation"] == "in_order" else "legal"

    for time, group in groupby(seq, key=lambda row: row[0]):
        step = [(k, e) for _, k, _, e in group]
        if any(k == 0 for k, _ in step) and any(k != 0 for k, _ in step):
            ambiguous_boundary = True
            find("simultaneous_reset_boundary", "unknown", time=time)
        accept_first = None
        for rank, e in step:
            if rank == 0:
                epoch += 1
                moved = outstanding if reset_rule != "retain" else []
                for inst in moved:
                    inst["status"] = {"flush": "flushed", "resend": "pending_resend"}.get(reset_rule, "reset_unspecified")
                limbo.extend(moved)
                find("reset", "legal" if reset_rule else "unknown", time=time, epoch=epoch,
                     resetRule=reset_rule, affected=[i["transactionKey"] for i in outstanding])
                if reset_rule != "retain":
                    outstanding = []
            elif rank == 1:
                retry = bool(e.get("retry"))
                if retry and retry_rule == "same_identity":
                    match = [i for i in outstanding if i["id"] == e["id"]]
                    if match:
                        match[-1]["attempts"] += 1
                        match[-1]["events"].append(e)
                        find("retry", "legal", time=time, transactionKey=match[-1]["transactionKey"])
                    else:
                        unresolved_retry.add(e["id"])
                        find("retry_without_original", "unknown", time=time, id=e["id"])
                    continue
                if retry and retry_rule is None:
                    unresolved_retry.add(e["id"])
                    find("retry_identity_unspecified", "unknown", time=time, id=e["id"])
                    continue
                accept_seq += 1
                inst = dict(transactionKey="%s#%d#%d" % (e["id"], epoch, accept_seq), id=e["id"], epoch=epoch,
                            acceptSequence=accept_seq, events=[e], status="outstanding", attempts=1)
                instances.append(inst)
                outstanding.append(inst)
                if retry:
                    find("retry", "legal", time=time, transactionKey=inst["transactionKey"], identity="new")
            elif rank == 2:
                if accept_first is None:
                    accept_first = len(outstanding)
                _complete(e, time, outstanding, limbo, instances, unresolved_retry, reset_rule,
                          same_rule, diff_rule, find, rule_status)
            elif rank == 3:
                find("abort_rule_unspecified", "unknown", time=time, id=e["id"])
            else:
                find("event_rule_unspecified", "unknown", time=time, id=e.get("id"), kind=e["kind"])
        if accept_first is None:
            accept_first = len(outstanding)
        samples.append(dict(time=time, settled=len(outstanding), acceptFirst=accept_first,
                            simultaneous=any(k == 1 for k, _ in step) and any(k == 2 for k, _ in step)))

    _check_limit(contract, samples, find)
    for inst in outstanding:
        find("missing_response", "violation" if observation_complete else "unknown",
             transactionKey=inst["transactionKey"], observationComplete=observation_complete)
    for inst in limbo:
        if inst["status"] == "pending_resend":
            find("resend_not_tracked", "unknown", transactionKey=inst["transactionKey"])
        elif inst["status"] == "reset_unspecified":
            find("reset_rule_unspecified", "unknown", transactionKey=inst["transactionKey"])
    return dict(instances=instances, findings=findings, outstanding=samples, behaviorVerified=False,
                stateUncertain=ambiguous_boundary,
                snapshotId=contract.get("snapshotId"), profileId=contract.get("profileId"))


def _anchor_extra(rule):
    anchors = rule.get("sourceAnchors") if rule else None
    return dict(sourceAnchors=anchors) if anchors else {}


def is_stale(result, snapshot_id, profile_id):
    """Evidence is current only when bound to exactly this snapshot and profile."""
    if result.get("snapshotId") is None or result.get("profileId") is None:
        return True
    return result["snapshotId"] != snapshot_id or result["profileId"] != profile_id


def _complete(e, time, outstanding, limbo, instances, unresolved_retry, reset_rule,
              same_rule, diff_rule, find, rule_status):
    ident, ref = e["id"], e.get("acceptSequence")
    same = [i for i in outstanding if i["id"] == ident]
    if ref is not None:
        target = next((i for i in same if i["acceptSequence"] == ref), None)
    else:
        target = same[0] if same else None
    if target is None:
        gone = [i for i in limbo if i["id"] == ident and i["status"] in
                ("flushed", "pending_resend", "reset_unspecified")
                and (ref is None or i["acceptSequence"] == ref)]
        if gone:
            inst = gone[0]
            status = "violation" if inst["status"] == "flushed" else "unknown"
            code = "stale_response_after_flush" if inst["status"] == "flushed" else "response_after_reset_unspecified"
            find(code, status, time=time, transactionKey=inst["transactionKey"])
            inst["status"] = "late_response"
        elif ident in unresolved_retry:
            find("response_for_unresolved_retry", "unknown", time=time, id=ident)
        elif any(i["id"] == ident and i["status"] in ("completed", "late_response")
                 and (ref is None or i["acceptSequence"] == ref) for i in instances):
            find("duplicate_response", "violation", time=time, id=ident)
        else:
            find("extra_response", "violation", time=time, id=ident)
        return
    older = [i for i in outstanding if i["acceptSequence"] < target["acceptSequence"]]
    if ref is None and len(same) > 1:
        find("same_id_order_unobservable", "unknown", time=time, id=ident)
    for other in older:
        if other["id"] == ident:
            find("same_id_order_violation" if rule_status(same_rule, True) == "violation" else "same_id_reorder",
                 rule_status(same_rule, True), time=time, transactionKey=target["transactionKey"],
                 overtook=other["transactionKey"], **_anchor_extra(same_rule))
        else:
            find("different_id_reorder", rule_status(diff_rule, True), time=time,
                 transactionKey=target["transactionKey"], overtook=other["transactionKey"],
                 **_anchor_extra(diff_rule))
    target["events"].append(e)
    target["status"] = "completed"
    outstanding.remove(target)


def _check_limit(contract, samples, find):
    limit, measure = contract.get("outstandingLimit"), contract.get("outstandingMeasure")
    if limit is None:
        return
    for s in samples:
        if s["settled"] > limit:
            find("outstanding_limit_exceeded", "violation", time=s["time"], count=s["settled"])
        elif s["simultaneous"] and s["acceptFirst"] > limit:
            status = {"accept_first": "violation", "settled": "legal"}.get(measure, "unknown")
            find("outstanding_boundary_" + ("exceeded" if status == "violation" else "simultaneous"),
                 status, time=s["time"], settled=s["settled"], acceptFirst=s["acceptFirst"])


# ---- Combination exploration candidates for docs/51 section 9.3 (Transaction / Ordering).
# Pure functions. Nothing is executed and no behavior is inferred from RTL or prose.
# - Seven categories are split into conditions (CASES); each condition is one candidate (docs/33-35).
# - Applicability comes only from an explicit declaration per condition. No declaration is `unknown`;
#   a `not_applicable` declaration without source anchors is rejected.
# - Exploration progress needs an evidence reference and is kept apart from applicability.
# - Candidates map to docs/09 obligations only via an explicit `orderingCategories` field.

CATEGORIES = (
    "same_id_vs_distinct_id",
    "multiple_in_flight",
    "accept_x_complete",
    "retry_x_response",
    "reset_x_stall",
    "timeout",
    "order_inversion",
)
CASES = {
    "same_id_vs_distinct_id": ("same_id", "distinct_id"),
    "multiple_in_flight": ("same_id", "distinct_id"),
    "accept_x_complete": ("accept_before_complete", "complete_before_accept", "same_time"),
    "retry_x_response": ("retry_before_response", "response_before_retry", "same_time"),
    "reset_x_stall": ("reset_before_stall", "reset_during_stall", "reset_after_stall"),
    "timeout": ("response_before_timeout", "response_after_timeout"),
    "order_inversion": ("same_id", "different_id"),
}
CASE_IDS = tuple(c + "." + k for c in CATEGORIES for k in CASES[c])
APPLICABILITY = ("applicable", "not_applicable", "unknown")
REACHABILITY = ("unknown", "reachable", "unreachable")
EXPECTED_DEFINITIONS = ("unknown", "defined")
_ID = re.compile(r"[A-Za-z0-9_.-]{1,128}")


def _ident(value, name):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("Invalid " + name)
    return value


def _anchors(decl):
    refs = decl.get("sourceAnchors")
    if refs is None:
        return []
    if not isinstance(refs, list) or not all(isinstance(r, str) and r for r in refs):
        raise ValueError("sourceAnchors must be a list of non-empty strings")
    return refs


def register_candidates(contract_id, profile_id, snapshot, declarations=None, explored=None):
    """Return one candidate per condition (CASE_IDS).

    declarations: {condition id: {"applicability": "applicable"|"not_applicable", "sourceAnchors": [...],
                                  "instanceScope": str, "reachability": ..., "expectedDefinition": ...}}
    explored: {condition id: evidence reference} for applicable conditions whose exploration was executed.
    Applicability, reachability, expected definition and evidence are kept as independent fields.
    """
    _ident(contract_id, "contract id")
    _ident(profile_id, "profile id")
    if not isinstance(snapshot, str) or not snapshot:
        raise ValueError("Invalid snapshot")
    declarations = declarations or {}
    explored = explored or {}
    for key in list(declarations) + list(explored):
        if key not in CASE_IDS:
            raise ValueError("Unknown ordering condition: " + repr(key))
    for key, ref in explored.items():
        if not isinstance(ref, str) or not ref:
            raise ValueError("Exploration requires an evidence reference: " + key)
    rows = []
    for case_id in CASE_IDS:
        category, case = case_id.split(".")
        decl = declarations.get(case_id)
        anchors, scope, reach, expected = [], "unknown", "unknown", "unknown"
        if decl is None:
            applicability = "unknown"
        else:
            applicability = decl.get("applicability")
            if applicability not in ("applicable", "not_applicable"):
                raise ValueError("Declaration must be applicable or not_applicable")
            anchors = _anchors(decl)
            if applicability == "not_applicable" and not anchors:
                raise ValueError("Exclusion of " + case_id + " requires source anchors")
            scope = decl.get("instanceScope") or "unknown"
            if not isinstance(scope, str):
                raise ValueError("instanceScope must be a string")
            reach = decl.get("reachability", "unknown")
            expected = decl.get("expectedDefinition", "unknown")
            if reach not in REACHABILITY or expected not in EXPECTED_DEFINITIONS:
                raise ValueError("Invalid reachability or expectedDefinition: " + case_id)
        ref = explored.get(case_id)
        if ref is not None and applicability != "applicable":
            raise ValueError("Only an applicable condition can be explored: " + case_id)
        if applicability == "applicable":
            progress = "explored" if ref is not None else "unexplored"
        else:
            progress = "not_started" if applicability == "unknown" else "excluded"
        rows.append(dict(id=contract_id + ":" + case_id, contractId=contract_id, category=category, case=case,
                         profileId=profile_id, snapshot=snapshot, instanceScope=scope,
                         approvalState="unapproved", applicability=applicability, reachability=reach,
                         expectedDefinition=expected, progress=progress, evidenceRef=ref, sourceAnchors=anchors))
    return rows


def register_loaded_contract(loaded, contract_id, declarations=None, explored=None):
    """Register candidates for a contract validated by model_loader.load_transaction_ordering()."""
    contract = loaded.get(contract_id)
    if contract is None or contract.get("kind") != "TransactionContract":
        raise ValueError("Unknown transaction contract: " + repr(contract_id))
    return register_candidates(contract_id, contract["profileId"], contract["baseSnapshotId"],
                               declarations, explored)


def map_obligations(candidates, obligations):
    """Attach obligation ids by explicit `orderingCategories` only; a profile mismatch never maps.

    Only current VerificationObligation records take part; deprecated or other records are ignored."""
    by_category = {}
    for ob in obligations:
        if ob.get("kind") != "VerificationObligation" or ob.get("lifecycle") == "deprecated":
            continue
        _ident(ob["id"], "obligation id")
        cats = ob.get("orderingCategories", [])
        if not isinstance(cats, list) or any(c not in CATEGORIES for c in cats):
            raise ValueError("Unknown ordering category on obligation " + ob["id"])
        for cat in cats:
            by_category.setdefault(cat, []).append(ob)
    result = []
    for row in candidates:
        ids = sorted({ob["id"] for ob in by_category.get(row["category"], [])
                      if ob.get("profileId") == row["profileId"]
                      and ob.get("snapshotId") == row["snapshot"]})
        mapping = "mapped" if ids else ("not_required" if row["applicability"] == "not_applicable" else "unmapped")
        result.append(dict(row, obligationIds=ids, obligationMapping=mapping))
    return result


def summarize(candidates, profile_id, snapshot):
    """Separate counts; unexplored, unknown, excluded and stale are never merged.

    Candidates bound to another profile or snapshot are stale and never make the summary complete."""
    current = lambda r: r["profileId"] == profile_id and r["snapshot"] == snapshot
    count = lambda pred: sum(1 for r in candidates if pred(r))
    return dict(total=len(candidates),
                unexplored=count(lambda r: r["progress"] == "unexplored"),
                explored=count(lambda r: r["progress"] == "explored"),
                notApplicable=count(lambda r: r["applicability"] == "not_applicable"),
                unknown=count(lambda r: r["applicability"] == "unknown"),
                unmappedObligations=count(lambda r: r.get("obligationMapping") == "unmapped"),
                stale=count(lambda r: not current(r)),
                complete=bool(candidates) and all(
                    current(r) and r["progress"] in ("explored", "excluded") and r.get("obligationMapping") != "unmapped"
                    for r in candidates))


def stale_candidates(candidates, profile_id, snapshot):
    """Candidates registered under another profile or snapshot no longer count as current."""
    return sorted(r["id"] for r in candidates if r["profileId"] != profile_id or r["snapshot"] != snapshot)


# ---- Draft-contract ordering judgment (docs/51 section 9.2, GUI feed for 9.4).
# Hyphenated vocabulary (in-order, same-id); rules the contract does not state yield "unknown".
ORDER = {"in-order", "free"}


def _draft_rule(contract, scope):
    matches = [r for r in contract.get("orderingRules") or [] if r.get("scope") == scope]
    if len(matches) != 1 or matches[0].get("relation") not in ORDER or matches[0].get("exceptions") != []:
        return None
    return matches[0]["relation"]


def _draft_anchors(contract, scope):
    matches = [r for r in contract.get("orderingRules") or [] if r.get("scope") == scope]
    return dict(sourceAnchors=matches[0]["sourceAnchors"]) if len(matches) == 1 and matches[0].get("sourceAnchors") else {}


def compare_reports(result, report):
    """Compare Core findings to a monitor/scoreboard report by (id, kind).

    Missing or malformed reports are unknown. This is a structural comparison,
    and never promotes a matching report to verified behavior.
    """
    def keys(rows):
        if not isinstance(rows, list):
            return None
        found = set()
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("kind"), str) or not row["kind"]:
                return None
            if row["kind"] == "unknown":
                continue
            ident = row.get("id")
            if ident is not None and not isinstance(ident, str):
                return None
            found.add((ident, row["kind"]))
        return found

    core = keys((result or {}).get("findings"))
    other = keys(report)
    def ordered(items):
        return [dict(id=ident, kind=kind) for ident, kind in sorted(items, key=lambda p: (p[0] or "", p[1]))]
    if core is None or other is None:
        return dict(state="unknown", match=[], coreOnly=ordered(core or set()), reportOnly=[])
    return dict(state="compared", match=ordered(core & other), coreOnly=ordered(core - other),
                reportOnly=ordered(other - core))


def analyze(contract, events):
    """Return per-ID timelines, outstanding counts, findings and unknowns."""
    same, diff = _draft_rule(contract, "same-id"), _draft_rule(contract, "different-id")
    reset_rule = contract.get("resetRule")
    limit = contract.get("outstandingLimit")
    simul = contract.get("simultaneousRule")
    insts, open_, timeline, findings, outstanding = [], [], {}, [], []
    epoch, last_done, unresolved_retry, unresolved_reset = {}, {}, set(), set()
    n_accept = 0

    def find(kind, ev, why, **extra):
        findings.append({"kind": kind, "seq": ev.get("seq"), "id": ev.get("id"),
                         "reason": why, **extra})

    evs = list(events)
    for i, ev in enumerate(evs):
        kind, tid = ev.get("kind"), ev.get("id")
        timeline.setdefault(tid, []).append({"seq": ev.get("seq"), "kind": kind})
        retry_rule = contract.get("retryRule")
        if kind == "accept" and ev.get("retry") and retry_rule not in _RETRY_RULES:
            unresolved_retry.add(tid)
            find("unknown", ev, "retry identity rule not defined")
        elif kind == "accept" and ev.get("retry") and retry_rule == "same_identity":
            original = [t for t in open_ if t["id"] == tid]
            if original:
                original[-1]["events"].append(ev.get("seq"))
            else:
                unresolved_retry.add(tid)
                find("unknown", ev, "retry without an outstanding original")
        elif kind == "accept":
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
                if tid in unresolved_retry:
                    find("unknown", ev, "response for retry whose identity rule is not defined")
                elif tid in unresolved_reset:
                    find("unknown", ev, "response after reset whose handling is not defined")
                elif any(t["id"] == tid and t["status"] == "flushed" for t in insts):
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
                                 "same-ID completion out of accept order",
                                 **_draft_anchors(contract, "same-id"))
                        elif same is None:
                            find("unknown", ev, "same-ID ordering rule not defined")
                    elif target is not open_[0]:
                        if diff == "in-order":
                            find("different-id-order-violation", ev,
                                 "different-ID completion out of accept order",
                                 **_draft_anchors(contract, "different-id"))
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
                    unresolved_reset.add(t["id"])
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
