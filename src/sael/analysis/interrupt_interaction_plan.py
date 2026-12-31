"""Register interrupt families and concrete stimulus vectors for docs/45 §9.3.

The existing interrupt rules own applicability. Decision-table identities, the
bounded exploration cursor and obligation mapping are reused without asserting
that a vector is reachable, executed or verified.
"""
from hashlib import sha256
import json

from sael.analysis.exploration_plan import new_cursor, page
from sael.analysis.interrupt_exploration import build_plan, enumerate_candidates, event_interaction_vectors
from sael.combination.decision_table import case_id, interrupt_candidate_rows
from sael.verification.coverage_report import map_interrupt_candidates_to_obligations


def plan_interrupt_interactions(table_id, profile, snapshot, sources, *, obligation_map=None,
                                known_obligations=(), expectations=(), explored=(), excluded=None,
                                reachability=None, cursor=None, page_size=100, vector_expectations=(), anchor_ids=None):
    """Return a revision-bound 33/34 registration and one 35 queue page.

    Explicit obligation_map keys are candidate IDs. Source records from another
    scope are reported and excluded. Vector expectations remain independently unknown.
    """
    if not all(isinstance(v, str) and v for v in (table_id, profile, snapshot)):
        raise ValueError("table, profile and snapshot are required")
    sources = list(sources)
    # Reuse the existing source identity checks, including duplicate IDs.
    enumerate_candidates(sources)
    known_obligations = set(known_obligations)
    scoped, rejected = [], []
    for source in sources:
        if source.get("profileId") != profile or source.get("snapshotId") != snapshot:
            rejected.append(dict(sourceId=source["id"], reason="source_mismatch"))
        else:
            scoped.append(source)
    scoped.sort(key=lambda source: source["id"])
    families = build_plan(scoped, expectations=expectations, explored=explored, excluded=excluded,
                          reachability=reachability, profile=profile, snapshot=snapshot)
    rows, registrations = interrupt_candidate_rows(table_id, profile, families)
    family_by_id = {item["id"]: item for item in families}
    vector_slots = {}
    known_anchors = set(anchor_ids) if anchor_ids is not None else set()
    for entry in vector_expectations:
        key = (entry.get("vectorId"), entry.get("slot"))
        if key in vector_slots:
            raise ValueError("Duplicate vector expectation")
        vector_slots[key] = entry
    consumed = set()
    for row in rows:
        family = family_by_id[row["candidateId"]]
        row.update(expectations=family["expectations"], explorationState=family["explorationState"])
    for source in scoped:
        for vector in event_interaction_vectors(source, profile=profile, snapshot=snapshot):
            stimulus = vector["stimulus"]
            tags = ["event_mask"]  # includes both event and mask boundary values
            if stimulus["event"] or stimulus["clear"]:
                tags.append("event_clear")
            if stimulus["event"] or stimulus["reset"]:
                tags.append("reset_event")
            if stimulus["pendingBefore"] and stimulus["maskBefore"] and not stimulus["masked"]:
                tags.append("unmask_pending")
            if source.get("triggerKind") == "level" and stimulus["event"]:
                tags.append("level_continuation")  # candidate relationship; continuity needs a trace
            slots = dict(vector["expectations"])
            for slot in slots:
                key = (vector["id"], slot)
                entry = vector_slots.get(key)
                if entry is None:
                    continue
                consumed.add(key)
                anchors = entry.get("sourceAnchorRefs")
                if ((entry.get("snapshot"), entry.get("profile")) != (snapshot, profile)
                        or not isinstance(anchors, list) or not anchors
                        or not all(isinstance(a, str) and a in known_anchors for a in anchors)
                        or entry.get("value") is None):
                    slots[slot] = dict(state="unknown", value=None, reason="scope_or_basis_unknown")
                else:
                    slots[slot] = dict(state="defined", value=entry["value"], sourceAnchorRefs=anchors)
            selections = {"interruptSource": source["id"], "interruptSnapshot": snapshot}
            selections.update({"interrupt_" + k: str(int(v)) for k, v in vector["stimulus"].items()})
            row_id = case_id(table_id, profile, selections)
            registrations[vector["id"]] = row_id
            rows.append(dict(id=row_id, candidateId=vector["id"], selections=selections,
                             stimulus=stimulus, familyRefs=[f + ":" + source["id"] for f in tags], expectations=slots,
                             specificationState="unknown", applicability="unknown", reachability="unknown",
                             candidateValue=None, verified=False, obligationRefs=[], traceRefs=[], evidenceRefs=[]))
    if consumed != set(vector_slots):
        raise ValueError("Unknown vector or expectation slot")
    mapped = map_interrupt_candidates_to_obligations(registrations, obligation_map or {}, set(known_obligations))
    by_row = {r["id"]: r for r in mapped["rows"]}
    rows = [dict(row, obligationRefs=by_row[row["id"]]["obligationRefs"],
                 obligationState=by_row[row["id"]]["obligationState"]) for row in rows]
    revision = sha256(json.dumps([snapshot, profile, scoped, obligation_map or {}, sorted(known_obligations), families, rows],
                                 sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    plan = dict(id="interrupt-" + table_id, revision=revision)
    queue, next_cursor = page(plan, cursor or new_cursor(plan["id"], revision), len(rows),
                              lambda i: rows[i], size=page_size)
    interactions = [dict(id=r["id"], candidateId=r["candidateId"],
                         category=r["selections"].get("interruptFamily", "event_interaction"),
                         sourceRefs=([r["selections"]["interruptSource"]] if "stimulus" in r
                                     else family_by_id[r["candidateId"]]["sourceRefs"]),
                         familyRefs=r.get("familyRefs", []), expectations=r.get("expectations", {}),
                         stimulus=r.get("stimulus"), behaviorVerified=False) for r in rows]
    return dict(rows=rows, registrations=registrations, interactions=interactions, rejected=rejected, queue=queue,
                cursor=next_cursor, behaviorVerified=False)
