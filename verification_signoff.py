"""Signoff gate table, drill-down and export for manually registered data (doc 66 §9)."""
import hashlib
import json

STATUSES = ("pass", "fail", "incomplete", "NA")


def digest(value):
    text = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(text.encode("utf8")).hexdigest()


def _evidence_state(item, baseline):
    """Classify one evidence item: ok / fail / demo / unexecuted / stale / unknown."""
    if item.get("demo"):
        return "demo"
    if item.get("snapshotId") != baseline["snapshotId"] or item.get("profile") not in baseline["profileRefs"]:
        return "stale"
    refs = baseline.get("selectedRunRefs")
    if refs is not None and item.get("runRef") not in refs:
        return "stale"
    if not item.get("executed"):
        return "unexecuted"
    status = item.get("status")
    if status == "pass":
        return "ok"
    if status == "fail":
        return "fail"
    return "unknown"


def _member_state(member, required_kinds, baseline):
    states = {}
    for kind in required_kinds:
        items = [e for e in member.get("evidence", []) if e.get("kind") == kind]
        if not items:
            states[kind] = "missing"
            continue
        found = [_evidence_state(e, baseline) for e in items]
        for s in ("fail", "ok"):
            if s in found:
                states[kind] = s
                break
        else:
            states[kind] = found[0]
    if any(s == "fail" for s in states.values()):
        return "fail", states
    if required_kinds and all(s == "ok" for s in states.values()):
        return "pass", states
    return "incomplete", states


def evaluate_gate(gate, baseline):
    kinds = gate.get("requiredEvidenceKinds", [])
    members = gate.get("members", [])
    waivers = set(baseline.get("waiverRefs", []))
    result = dict(gateRef=gate["id"], kind=gate.get("kind"), required=gate.get("required", True),
                  ip=gate.get("scope", {}).get("ip"), profile=gate.get("scope", {}).get("profile"),
                  ownerRef=gate.get("ownerRef"), memberRefs=[m["id"] for m in members],
                  blockingRefs=[], riskRefs=[], evidenceRefs=[], acceptedRiskRefs=[])
    blocking = result["blockingRefs"]
    if gate.get("na"):
        na = gate["na"]
        ok = bool(na.get("approvalRef") and na.get("reason"))
        result.update(status="NA" if ok else "incomplete", numerator=None, denominator=None,
                      unapprovedRefs=[], memberStates={},
                      reason="NA承認済み" if ok else "NAの承認根拠が不足")
        if not ok:
            blocking.append(gate["id"])
        return result
    approved = [m for m in members if m.get("approved")]
    unapproved = [m["id"] for m in members if not m.get("approved")]
    passed = 0
    states = {}
    for m in approved:
        state, detail = _member_state(m, kinds, baseline)
        states[m["id"]] = detail
        result["evidenceRefs"] += [e["ref"] for e in m.get("evidence", []) if e.get("ref")]
        if state == "pass":
            passed += 1
        else:
            blocking.append(m["id"])
            result["riskRefs"].append(m["id"])
            if state == "fail" and m.get("waiverRef") in waivers:
                result["acceptedRiskRefs"].append(m["id"])
    result.update(numerator=passed, denominator=len(approved), memberStates=states,
                  unapprovedRefs=unapproved)
    threshold = gate.get("criterion", {}).get("threshold")
    failed = any(d == "fail" for st in states.values() for d in st.values())
    if failed:
        status, reason = "fail", "必須証跡のFAILあり"
    elif unapproved:
        status, reason = "incomplete", "未承認の分母あり"
    elif not approved:
        status, reason = "incomplete", "分母が空"
    elif not isinstance(threshold, (int, float)) or isinstance(threshold, bool) or not 0 <= threshold <= 1:
        status, reason = "incomplete", "閾値が未定義 (unknown)"
    elif passed / len(approved) < threshold:
        status, reason = "incomplete", "未評価・古い・欠落の証跡あり"
    else:
        status, reason = "pass", "閾値を満たす"
    result.update(status=status, reason=reason)
    return result


def evaluate(baseline, gates):
    results = [evaluate_gate(g, baseline) for g in gates]
    blockers = [r for r in results if r["required"] and r["status"] in ("fail", "incomplete")]
    overall = ("fail" if any(r["status"] == "fail" for r in blockers)
               else "incomplete" if blockers or not any(r["required"] for r in results) else "pass")
    return dict(baselineDigest=digest(baseline), overall=overall, gates=results,
                gateResultDigest=digest(results))


def gate_table(evaluation):
    """Rows by IP/profile; unknown values stay None rather than defaulting."""
    rows = []
    for r in evaluation["gates"]:
        rows.append(dict(ip=r["ip"], profile=r["profile"], gateRef=r["gateRef"], status=r["status"],
                         ratio=None if r["denominator"] is None else f'{r["numerator"]}/{r["denominator"]}',
                         unmet=list(r["blockingRefs"]), evidenceRefs=list(r["evidenceRefs"]),
                         ownerRef=r["ownerRef"], riskRefs=list(r["riskRefs"]), reason=r["reason"]))
    return sorted(rows, key=lambda x: (x["ip"] or "", x["profile"] or "", x["gateRef"]))


def drill_down(gate, gate_result):
    """gate -> obligation -> checkpoint -> source/code/evidence; missing links are explicit."""
    out = []
    for m in gate.get("members", []):
        out.append(dict(obligationRef=m["id"], checkpointRef=m.get("checkpointRef"),
                        sourceAnchor=m.get("sourceAnchor"), codeRef=m.get("codeRef"),
                        evidenceRefs=[e.get("ref") for e in m.get("evidence", [])],
                        missing=[k for k in ("checkpointRef", "sourceAnchor", "codeRef") if not m.get(k)],
                        state=gate_result.get("memberStates", {}).get(m["id"])))
    return out


def classify_decisions(decisions, evaluation):
    """Decisions bound to a different baseline/gate result stay as history, never current."""
    current, history = [], []
    for d in decisions:
        match = (d.get("baselineDigest") == evaluation["baselineDigest"]
                 and d.get("gateResultDigest") == evaluation["gateResultDigest"])
        (current if match else history).append(
            dict(d, current=match, supersededBy=None if match else evaluation["baselineDigest"]))
    return current, history


def export(baseline, gates, decisions):
    ev = evaluate(baseline, gates)
    current, history = classify_decisions(decisions, ev)
    unresolved = [dict(gateRef=r["gateRef"], status=r["status"], blockingRefs=r["blockingRefs"],
                       unapprovedRefs=r.get("unapprovedRefs", []), reason=r["reason"])
                  for r in ev["gates"] if r["status"] in ("fail", "incomplete")]
    approved = [d for d in current if d.get("decision") == "approve"]
    return dict(baselineDigest=ev["baselineDigest"], baseline=baseline,
                aggregationPolicyRefs=baseline.get("aggregationPolicyRefs", []),
                overall=ev["overall"], signedOff=ev["overall"] == "pass" and bool(approved),
                gates=ev["gates"], gateResultDigest=ev["gateResultDigest"],
                unresolved=unresolved, approvals=current, approvalHistory=history)
