"""Scoped docs/47 §9.3 registration using the existing power exploration rules."""
from hashlib import sha256
import json

from sael.analysis.exploration_plan import new_cursor, page
from sael.analysis.power_exploration import register
from sael.combination.decision_table import case_id
from sael.combination.interaction_cases import POWER_INTERACTION_CATEGORIES
from sael.verification.coverage_report import map_power_candidates_to_obligations


def plan_power_scope(table, contract, *, spec_version, obligations=(), links=None, cursor=None, page_size=100):
    """Register pending and unknown candidates without treating registration as execution."""
    if not isinstance(contract, dict):
        raise ValueError("power contract required")
    profile, snapshot = contract.get("profile"), contract.get("snapshot")
    if not all(isinstance(x, str) and x for x in (table, profile, snapshot, spec_version)):
        raise ValueError("table, profile, snapshot and spec_version required")
    scoped = dict(contract)
    rejected = []
    scoped["exclusions"] = []
    for item in contract.get("exclusions", []):
        if (item.get("snapshot"), item.get("profile"), item.get("specVersion")) != (snapshot, profile, spec_version):
            rejected.append(dict(id=item.get("domainId"), reason="exclusion_scope_mismatch"))
        else:
            scoped["exclusions"].append(item)
    scoped["explored"] = {}
    for cid, record in contract.get("explored", {}).items():
        if not isinstance(record, dict):
            raise ValueError("exploration record must be an object")
        current = (record.get("snapshot"), record.get("profile"), record.get("specVersion")) == (
            snapshot, profile, spec_version) and bool(record.get("evidenceRef"))
        scoped["explored"][cid] = record if current else dict(snapshot=None, profile=None)

    current_obligations = []
    for ob in obligations:
        if ob.get("snapshotId") != snapshot or ob.get("profileId") != profile:
            rejected.append(dict(id=ob.get("id"), reason="obligation_scope_mismatch"))
        else:
            current_obligations.append(ob)
    links = dict(links or {})
    # Enumerate first so links are checked against real candidates.
    result = register(scoped)
    ids = {c["id"] for c in result["candidates"]}
    if not set(scoped["explored"]) <= ids:
        raise ValueError("exploration names an unknown candidate")
    if not set(links) <= ids:
        raise ValueError("link names an unknown candidate")
    mapped = map_power_candidates_to_obligations({cid: cid for cid in ids}, links, current_obligations, profile)
    # The shared mapping reports dangling refs rather than accepting partial links.
    valid_links = {row["candidateId"]: row["obligationRefs"] for row in mapped["rows"]
                   if row["obligationState"] == "mapped"}
    result = register(scoped, {o["id"] for o in current_obligations if "id" in o}, valid_links)
    rows = []
    for candidate in result["candidates"]:
        if candidate["status"] not in ("unexplored", "stale", "unknown"):
            continue
        selections = dict(powerDomain=candidate["domainId"], powerCandidate=candidate["id"],
                          snapshot=snapshot, specVersion=spec_version)
        row_id = case_id(table, profile, selections)
        rows.append(dict(id=row_id, candidateId=candidate["id"], selections=selections,
                         category=candidate["category"], refs=candidate["refs"],
                         explorationState=candidate["status"], axes=candidate["axes"],
                         obligationRefs=candidate["obligationRefs"], specificationState="unknown",
                         behaviorVerified=False, evidenceRefs=[], traceRefs=[]))
    rows.sort(key=lambda row: row["candidateId"])
    interactions = [dict(id=r["id"], candidateId=r["candidateId"], category=r["category"], refs=r["refs"],
                         timing="unknown", resource="unknown", behaviorVerified=False)
                    for r in rows if r["category"] in POWER_INTERACTION_CATEGORIES]
    registrations = {row["candidateId"]: row["id"] for row in rows}
    revision = sha256(json.dumps([scoped, spec_version, links, current_obligations], sort_keys=True,
                                 separators=(",", ":")).encode()).hexdigest()
    plan = dict(id="power-scope-" + table, revision=revision)
    queue, next_cursor = page(plan, cursor or new_cursor(plan["id"], revision), len(rows),
                              lambda i: rows[i], size=page_size)
    return dict(rows=rows, registrations=registrations, interactions=interactions, candidates=result["candidates"],
                obligationMapping=mapped, rejected=rejected, queue=queue, cursor=next_cursor,
                behaviorVerified=False)
