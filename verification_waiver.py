"""docs/65 §9.2 waiver validity rules (pure functions, no I/O)."""
from datetime import datetime, timezone

CATEGORIES = ("not_applicable", "unreachable", "known_defect", "tool_limitation")
REQUIRED = ("id", "ruleId", "targetId", "targetDigest", "profileId", "revision", "expiresAt")


def parse_utc(text):
    if not isinstance(text, str) or not text:
        return None
    try:
        value = datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith("Z") else text)
    except ValueError:
        return None
    if value.tzinfo is None:
        return None
    return value.astimezone(timezone.utc)


def _result(waiver, state, reasons, reapproval=False):
    return {"waiverId": waiver.get("id"), "category": waiver.get("category"),
            "state": state, "reasons": reasons, "reapprovalRequired": reapproval}


def check_waiver(waiver, target, now, approvals=(), *, scope_confirmed=False):
    """state: valid | invalid | expired | unknown. `now` must be tz-aware (fixed reference time)."""
    if not isinstance(waiver, dict):
        return _result({}, "unknown", ["waiver_not_object"])
    missing = [k for k in REQUIRED if waiver.get(k) in (None, "")]
    if missing:
        state = "unknown" if missing == ["expiresAt"] else "invalid"
        return _result(waiver, state, ["missing:" + k for k in missing])
    if not isinstance(now, datetime) or now.tzinfo is None:
        return _result(waiver, "unknown", ["reference_time_not_utc"])
    category = waiver.get("category")
    if category not in CATEGORIES:
        return _result(waiver, "unknown", ["category_unknown"])
    expires = parse_utc(waiver["expiresAt"])
    if expires is None:
        return _result(waiver, "invalid", ["expiresAt_unparseable"])
    reasons, reapproval = [], False
    if waiver["targetId"] != target.get("id"):
        reasons.append("target_id_mismatch")
    if waiver["ruleId"] != target.get("ruleId"):
        reasons.append("rule_mismatch")
    if waiver["profileId"] != target.get("profileId"):
        reasons.append("profile_mismatch")
    if waiver["targetDigest"] != target.get("digest"):
        reasons.append("semantic_digest_changed")
        reapproval = True
    if waiver.get("instanceRef") is not None and waiver["instanceRef"] not in target.get("instances", ()):
        reasons.append("instance_missing")
    refs = waiver.get("evidenceRefs")
    if refs is not None and not set(refs) <= set(target.get("evidenceIds", ())):
        reasons.append("evidence_lost")
        reapproval = True
    if "assumptionDigest" in waiver and waiver["assumptionDigest"] != target.get("assumptionDigest"):
        reasons.append("assumption_changed")
        reapproval = True
    ok = [a for a in approvals if a.get("id") == waiver.get("approvalRef")
          and a.get("status") == "approved" and a.get("waiverId") == waiver["id"]
          and a.get("revision") == waiver["revision"] and a.get("approver")
          and a.get("category") == category]
    if not ok:
        reasons.append("approval_missing")
    if reasons:
        return _result(waiver, "invalid", reasons, reapproval)
    if category == "unreachable" and not scope_confirmed:
        return _result(waiver, "unknown", ["unreachable_scope_unconfirmed"])
    if now.astimezone(timezone.utc) >= expires:
        return _result(waiver, "expired", ["expired"])
    return _result(waiver, "valid", [])


def apply_waivers(items, checked):
    """items: [{id, status}]; checked: [(waiver, check_waiver result)]."""
    by_target = {}
    for waiver, res in checked:
        by_target.setdefault(waiver["targetId"], []).append(res)
    rows, excluded = [], 0
    for item in items:
        row = {"id": item["id"], "status": item["status"], "excluded": False,
               "riskAccepted": False, "waiverStates": []}
        for res in by_target.get(item["id"], ()):
            row["waiverStates"].append({"waiverId": res["waiverId"], "category": res["category"],
                                        "state": res["state"], "reasons": res["reasons"]})
            if res["state"] != "valid":
                continue
            if res["category"] == "not_applicable":
                row["excluded"] = True
            elif res["category"] == "known_defect":
                row["riskAccepted"] = True
        excluded += row["excluded"]
        rows.append(row)
    return {"rows": rows, "denominatorBefore": len(items), "denominatorAfter": len(items) - excluded,
            "excluded": excluded, "riskAccepted": sum(r["riskAccepted"] for r in rows)}
