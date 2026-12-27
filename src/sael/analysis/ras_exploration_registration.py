"""Scoped docs/46 §9.3 registration without treating an obligation link as exploration."""
from hashlib import sha256
import json

from sael.analysis import ras_exploration as ras
from sael.analysis.exploration_plan import new_cursor, page
from sael.combination.decision_table import ras_candidate_rows
from sael.combination.interaction_cases import register_ras_candidates


def plan_ras_scope(table, protection, *, profile, snapshot, spec_version, obligations=(), exclusions=(),
                   explored=None, cursor=None, page_size=100, **rules):
    """Register candidates for one protection and version.

    An obligation is a plan link. Only separately supplied, scope-matched
    exploration records remove a defined candidate from the remaining queue.
    """
    if not all(isinstance(x, str) and x for x in (table, profile, snapshot, spec_version)):
        raise ValueError("table, profile, snapshot and spec_version required")
    if not isinstance(protection, dict) or not protection.get("id"):
        raise ValueError("protection id required")
    if protection.get("profileId") != profile or protection.get("snapshotId") != snapshot:
        raise ValueError("protection scope mismatch")
    candidates = ras.bind_scope(ras.enumerate_candidates(protection, **rules), profile, spec_version)
    ids = {c["id"] for c in candidates}
    accepted, rejected = [], []
    for obligation in obligations:
        if obligation.get("profileId") != profile or obligation.get("snapshotId") != snapshot:
            rejected.append(dict(id=obligation.get("id"), reason="obligation_scope_mismatch"))
        else:
            accepted.append(obligation)
    mapped = ras.map_to_obligations(candidates, accepted, exclusions)
    explored = dict(explored or {})
    if not set(explored) <= ids:
        raise ValueError("exploration references an unknown candidate")
    expected_scope = dict(profile=profile, snapshot=snapshot, specVersion=spec_version)
    for item in mapped:
        cid = item["candidateRef"]
        if item["state"] == "not_applicable" and cid in explored:
            raise ValueError("candidate cannot be both excluded and explored")
        if item["state"] == "explored":
            # The existing mapper labels a mapped candidate explored. Mapping
            # alone carries no exploration evidence.
            item["state"] = "not_explored"
        if cid in explored:
            record = explored[cid]
            current = (isinstance(record, dict) and isinstance(record.get("evidenceRef"), str)
                       and bool(record["evidenceRef"].strip())
                       and all(record.get(k) == v for k, v in expected_scope.items()))
            item["explorationEvidence"] = "current" if current else "stale"
            if current and item["state"] != "unknown":
                item["state"] = "explored"
    registration = register_ras_candidates(candidates, mapped, profile, spec_version)
    rows, refs = ras_candidate_rows(table, profile, registration["registered"])
    # Protection identity must participate in case identity across multiple
    # protection scopes using the same table.
    from sael.combination.decision_table import case_id
    for row in rows:
        row["selections"]["protection"] = protection["id"]
        row["selections"]["snapshot"] = snapshot
        row["selections"]["specVersion"] = spec_version
        row["id"] = case_id(table, profile, row["selections"])
        refs[row["candidateId"]] = row["id"]
    revision = sha256(json.dumps([protection, profile, snapshot, spec_version, candidates, mapped],
                                 sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    plan = dict(id="ras-scope-" + table + "-" + protection["id"], revision=revision)
    queue, next_cursor = page(plan, cursor or new_cursor(plan["id"], revision), len(rows),
                              lambda i: rows[i], size=page_size)
    by_id = {c["id"]: c for c in candidates}
    interactions = [dict(id=row["id"], candidateId=row["candidateId"], axis=by_id[row["candidateId"]]["axis"],
                         inputs={k: v for k, v in by_id[row["candidateId"]].items()
                                 if k in ("weight", "site", "op", "mask")},
                         behaviorVerified=False) for row in rows]
    return dict(rows=rows, registrations=refs, interactions=interactions, mapping=mapped, rejected=rejected, queue=queue,
                cursor=next_cursor, behaviorVerified=False)
