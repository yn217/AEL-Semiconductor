"""Paged manual operation skeletons from a snapshot-bound candidate catalog."""
from combination_catalog import CombinationCatalog
from exploration_plan import KINDS, new_cursor, page, scope_statement, skeleton_at, skeleton_count
from integer_partitions import digest
import exploration_queue as queue
from datetime import datetime, timezone
import json


def register_page(model, entries, kind, operations, conn, run_id, size=100):
    """Atomically register one page in the opt-in candidate queue."""
    if not isinstance(run_id, str) or not 1 <= len(run_id) <= 128:
        raise ValueError("Invalid run ID")
    if type(size) is not int or not 1 <= size <= 200:
        raise ValueError("Invalid page size")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    existing = conn.execute("SELECT * FROM exploration_run WHERE run_id=?", (run_id,)).fetchone()
    if existing:
        if existing["project_id"] != model.config["projectId"]:
            raise queue.QueueError("Run belongs to another project")
        if existing["snapshot_id"] != model.snapshot_id or existing["profile_id"] != model.profile:
            queue.mark_stale(conn, run_id, digest([model.snapshot_id, model.profile]), now)
            raise queue.QueueError("Run snapshot or profile changed; use a new run ID")
    first = explore(model, entries, kind, operations, size=1)
    plan = first["plan"]
    if existing:
        if existing["input_digest"] != plan["id"]:
            raise queue.QueueError("Run input changed; use a new run ID")
        if existing["state"] in ("stale", "canceled"):
            raise queue.QueueError("Run is no longer active")
    else:
        conn.execute("BEGIN IMMEDIATE")
        try:
            queue.create_run(conn, dict(runId=run_id, projectId=model.config["projectId"],
                snapshotId=model.snapshot_id, profileId=model.profile, planId=run_id,
                planRevision=1, inputDigest=plan["id"], total=first["total"]), now)
            conn.execute("UPDATE exploration_run SET frozen_input_json=? WHERE run_id=?",
                         (json.dumps(dict(kind=kind, operations=first["operations"]), sort_keys=True), run_id))
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    state = queue.progress(conn, run_id)
    if state["exhausted"]:
        return dict(runId=run_id, progress=state, page=None, evaluated=False)
    cursor = dict(planId=plan["id"], revision=plan["revision"],
                  nextOrdinal=state["enumerated"], exhausted=False)
    result = explore(model, entries, kind, operations, cursor, size)
    end = result["cursor"]
    items = [(row["ordinal"], digest([plan["id"], row["ordinal"]])) for row in result["rows"]]
    queue.save_page(conn, run_id, state["enumerated"], items, end["nextOrdinal"], end["exhausted"], now)
    return dict(runId=run_id, progress=queue.progress(conn, run_id), page=result, evaluated=False)


def explore(model, entries, kind, operation_ids, cursor=None, size=100):
    if kind not in KINDS:
        raise ValueError("Unknown skeleton kind")
    catalog = CombinationCatalog(model, entries)
    if catalog.errors:
        raise ValueError("Catalog contains invalid entries")
    if (not isinstance(operation_ids, list) or not operation_ids
            or any(not isinstance(key, str) or not catalog.get(key, "OperationDefinition")
                   for key in operation_ids) or len(set(operation_ids)) != len(operation_ids)):
        raise ValueError("Select distinct valid operation IDs")
    operations = sorted(operation_ids)
    catalog_ids = sorted(key for key in catalog.records if catalog.get(key, "OperationDefinition"))
    # Bind cursors to the full catalog, snapshot, profile, selection and relation.
    plan = dict(id=digest([model.snapshot_id, model.profile, entries, operations, kind]), revision=1)
    if cursor is None:
        cursor = new_cursor(plan["id"], plan["revision"])
    elif not isinstance(cursor, dict) or set(cursor) != {"planId", "revision", "nextOrdinal", "exhausted"}:
        raise ValueError("Invalid cursor")
    total = skeleton_count(kind, len(operations))
    rows, next_cursor = page(plan, cursor, total,
                             lambda i: skeleton_at(kind, operations, i), size)
    selected = set(operations)
    return dict(snapshotId=model.snapshot_id, profileId=model.profile, plan=plan, kind=kind,
                operations=operations, unselectedOperations=[key for key in catalog_ids if key not in selected],
                total=str(total), rows=rows, cursor=next_cursor, scope=scope_statement(len(operations)),
                status="skeletons_only", evaluated=False, approved=False)
