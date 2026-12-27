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
                                reachability=None, cursor=None, page_size=100):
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
    for row in rows:
        family = family_by_id[row["candidateId"]]
        row.update(expectations=family["expectations"], explorationState=family["explorationState"])
    for source in scoped:
        for vector in event_interaction_vectors(source, profile=profile, snapshot=snapshot):
            selections = {"interruptSource": source["id"], "interruptSnapshot": snapshot}
            selections.update({"interrupt_" + k: str(int(v)) for k, v in vector["stimulus"].items()})
            row_id = case_id(table_id, profile, selections)
            registrations[vector["id"]] = row_id
            rows.append(dict(id=row_id, candidateId=vector["id"], selections=selections,
                             stimulus=vector["stimulus"], expectations=vector["expectations"],
                             specificationState="unknown", applicability="unknown", reachability="unknown",
                             candidateValue=None, verified=False, obligationRefs=[], traceRefs=[], evidenceRefs=[]))
    mapped = map_interrupt_candidates_to_obligations(registrations, obligation_map or {}, set(known_obligations))
    by_row = {r["id"]: r for r in mapped["rows"]}
    rows = [dict(row, obligationRefs=by_row[row["id"]]["obligationRefs"],
                 obligationState=by_row[row["id"]]["obligationState"]) for row in rows]
    revision = sha256(json.dumps([snapshot, profile, scoped, obligation_map or {}, sorted(known_obligations), families],
                                 sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    plan = dict(id="interrupt-" + table_id, revision=revision)
    queue, next_cursor = page(plan, cursor or new_cursor(plan["id"], revision), len(rows),
                              lambda i: rows[i], size=page_size)
    interactions = [dict(id=r["id"], candidateId=r["candidateId"],
                         category=r["selections"].get("interruptFamily", "event_interaction"),
                         sourceRefs=([r["selections"]["interruptSource"]] if "stimulus" in r
                                     else family_by_id[r["candidateId"]]["sourceRefs"]),
                         stimulus=r.get("stimulus"), behaviorVerified=False) for r in rows]
    return dict(rows=rows, registrations=registrations, interactions=interactions, rejected=rejected, queue=queue,
                cursor=next_cursor, behaviorVerified=False)
