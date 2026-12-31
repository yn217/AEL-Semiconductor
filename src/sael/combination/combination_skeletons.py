"""Paged manual operation skeletons from a snapshot-bound candidate catalog."""
from combination_catalog import CombinationCatalog
from exploration_plan import KINDS, new_cursor, page, progress as completion_rate, scope_statement, skeleton_at, skeleton_count
from exploration_status import completion_counts
from integer_partitions import digest
import exploration_queue as queue
from datetime import datetime, timedelta, timezone
import json
import re


def _progress(conn, run_id):
    state = queue.progress(conn, run_id, include_completion=True)
    counts = state.pop("completionCounts")
    total = None if state["total"] is None else int(state["total"])
    enumerated = int(state["enumerated"])
    stages = completion_counts(total, enumerated, state["exhausted"], counts, budget_stopped=state["budgetExhausted"])
    return dict(state, completion=dict(stages, cursor=state["enumerated"]),
                rate=completion_rate(total, enumerated)["rate"])


def _frozen_scope(model, entries, kind, first, budget):
    plan = first["plan"]
    return dict(kind=kind, operations=first["operations"], unselectedOperations=first["unselectedOperations"],
                notEnumerated=first["scope"]["notEnumerated"], catalogDigest=digest([entries]),
                plan=dict(id=plan["id"], revision=plan["revision"], snapshotId=model.snapshot_id, profileId=model.profile,
                          inputDigest=plan["id"], orderedAxes=first["operations"], relationKinds=[kind],
                          maxArity=first["scope"]["maxArity"], maxCases=budget))


def _stored_scope(conn, run_id):
    return json.loads(conn.execute("SELECT frozen_input_json FROM exploration_run WHERE run_id=?", (run_id,)).fetchone()[0])


def register_page(model, entries, kind, operations, conn, run_id, size=100, *, at_ordinal=None, budget=None):
    """Atomically register one page in the opt-in candidate queue."""
    if not isinstance(run_id, str) or not 1 <= len(run_id) <= 128:
        raise ValueError("Invalid run ID")
    if type(size) is not int or not 1 <= size <= 200:
        raise ValueError("Invalid page size")
    if budget is not None:
        queue._decimal(budget, "budget")
    if at_ordinal is not None and (not isinstance(at_ordinal, str)
            or not re.fullmatch(r"0|[1-9][0-9]{0,255}", at_ordinal)):
        raise ValueError("Invalid requested ordinal")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    existing = conn.execute("SELECT * FROM exploration_run WHERE run_id=?", (run_id,)).fetchone()
    if existing:
        if existing["project_id"] != model.config["projectId"]:
            raise queue.QueueError("Run belongs to another project")
        if existing["snapshot_id"] != model.snapshot_id or existing["profile_id"] != model.profile:
            queue.mark_stale(conn, run_id, digest([model.snapshot_id, model.profile]), now)
            raise queue.QueueError("Run snapshot or profile changed; use a new run ID")
        # A changed catalog may no longer contain the selected operations.
        # Invalidate the old run before attempting to validate that selection.
        if _stored_scope(conn, run_id)["catalogDigest"] != digest([entries]):
            queue.mark_stale(conn, run_id, digest([model.snapshot_id, model.profile, entries]), now)
            raise queue.QueueError("Run catalog changed; use a new run ID")
    first = explore(model, entries, kind, operations, size=1)
    plan = first["plan"]
    if existing:
        if existing["input_digest"] != plan["id"]:
            if _stored_scope(conn, run_id)["catalogDigest"] != digest([entries]):
                queue.mark_stale(conn, run_id, plan["id"], now)
            raise queue.QueueError("Run input changed; use a new run ID")
        if existing["state"] in ("stale", "canceled"):
            raise queue.QueueError("Run is no longer active")
        if budget is not None and budget != existing["budget"]:
            raise queue.QueueError("Run budget is fixed by its plan; use a new run ID")
    else:
        if at_ordinal not in (None, "0"):
            raise queue.QueueError("A new run must start at ordinal zero")
        conn.execute("BEGIN IMMEDIATE")
        try:
            # Another process may have created this run after the first lookup.
            # Re-enter the normal validation/replay path after releasing the lock.
            created = conn.execute("SELECT 1 FROM exploration_run WHERE run_id=?", (run_id,)).fetchone()
            if created:
                conn.execute("COMMIT")
                return register_page(model, entries, kind, operations, conn, run_id, size,
                                     at_ordinal=at_ordinal, budget=budget)
            run_spec = dict(runId=run_id, projectId=model.config["projectId"],
                snapshotId=model.snapshot_id, profileId=model.profile, planId=run_id,
                planRevision=1, inputDigest=plan["id"], total=first["total"],
                budget='1000000' if budget is None else budget)
            queue.create_run(conn, run_spec, now)
            conn.execute("UPDATE exploration_run SET frozen_input_json=? WHERE run_id=?",
                         (json.dumps(_frozen_scope(model, entries, kind, first, run_spec["budget"]), sort_keys=True), run_id))
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    state = queue.progress(conn, run_id)
    if at_ordinal is not None and int(at_ordinal) != int(state["enumerated"]):
        start, registered = int(at_ordinal), int(state["enumerated"])
        if start > registered or min(start + size, int(first["total"])) > registered:
            raise queue.QueueError("Requested page is not fully registered; resume at the stored cursor")
        plan = first["plan"]
        cursor = dict(planId=plan["id"], revision=plan["revision"], nextOrdinal=at_ordinal, exhausted=False)
        result = explore(model, entries, kind, operations, cursor, size)
        # Reconstruct only a fully registered page. Never fill a gap during replay.
        for row in result["rows"]:
            stored = conn.execute("SELECT target_key FROM exploration_item WHERE run_id=? AND ordinal=?",
                                  (run_id, row["ordinal"])).fetchone()
            if not stored or stored["target_key"] != digest([plan["id"], row["ordinal"]]):
                raise queue.QueueError("Registered page is missing or inconsistent")
        return dict(runId=run_id, progress=_progress(conn, run_id), page=result, scope=_stored_scope(conn, run_id),
                    evaluated=False, replayed=True)
    if state["exhausted"]:
        return dict(runId=run_id, progress=_progress(conn, run_id), page=None, scope=_stored_scope(conn, run_id),
                    evaluated=False)
    cursor = dict(planId=plan["id"], revision=plan["revision"],
                  nextOrdinal=state["enumerated"], exhausted=False)
    result = explore(model, entries, kind, operations, cursor, size)
    end = result["cursor"]
    items = [(row["ordinal"], digest([plan["id"], row["ordinal"]])) for row in result["rows"]]
    try:
        queue.save_page(conn, run_id, state["enumerated"], items, end["nextOrdinal"], end["exhausted"], now)
    except queue.QueueError:
        # A concurrent process may have committed exactly this page. Replay
        # the original ordinal rather than advancing or registering a gap.
        latest = queue.progress(conn, run_id)
        if int(latest["enumerated"]) > int(state["enumerated"]):
            return register_page(model, entries, kind, operations, conn, run_id, size,
                                 at_ordinal=state["enumerated"], budget=budget)
        raise
    return dict(runId=run_id, progress=_progress(conn, run_id), page=result, scope=_stored_scope(conn, run_id),
                evaluated=False)


def _current_plan_id(model, entries, kind, operations):
    try:
        return explore(model, entries, kind, operations, size=1)["plan"]["id"]
    except ValueError:
        return None


def work_run(model, entries, kind, operations, conn, run_id, request_id, action, params, now=None):
    """Product entry for acquire / commit / finalize / retry / pause / resume with an idempotent work_request receipt.

    A repeated request_id with the same content returns the stored response and changes nothing, so a lost
    response can be recovered by resending. Same id with other content is a conflict. Any input change
    (snapshot, profile, catalog, selection or kind) stales the run before the step is refused.
    """
    if action not in ("acquire", "commit", "finalize", "retry", "pause", "resume", "recover", "approve", "cancel") or not isinstance(params, dict):
        raise ValueError("Invalid work action")
    if action == "finalize" and type(params.get("budgetStopped", False)) is not bool:
        raise queue.QueueError("budgetStopped must be a boolean")
    now = now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    run = conn.execute("SELECT project_id,snapshot_id,profile_id,input_digest,state FROM exploration_run WHERE run_id=?",
                       (run_id,)).fetchone()
    if not run or run["project_id"] != model.config["projectId"]:
        raise queue.QueueError("Unknown run for this project")
    current = _current_plan_id(model, entries, kind, operations)
    if run['state'] != 'stale':
        if (run['snapshot_id'], run['profile_id']) != (model.snapshot_id, model.profile):
            queue.mark_stale(conn, run_id, digest([model.snapshot_id, model.profile]), now)
            raise queue.QueueError("Run snapshot or profile changed; use a new run ID")
        if current != run['input_digest']:
            queue.mark_stale(conn, run_id, current or digest(["unavailable", run_id]), now)
            raise queue.QueueError("Run input changed; use a new run ID")
    if run['state'] in ('stale', 'canceled') and action != "finalize":
        raise queue.QueueError("Run is no longer active")

    def respond():
        if action == "recover":
            count = queue.recover_expired_leases(conn, run_id, now)
            return dict(action=action, recovered=count)
        if action == "retry":
            queue.retry(conn, run_id, params.get("targetKey"), now)
            return dict(action=action, targetKey=params["targetKey"])
        if action == "approve":
            queue.approve(conn, run_id, params.get("targetKey"), now)
            return dict(action=action, targetKey=params["targetKey"])
        if action == "cancel":
            queue.cancel(conn, run_id, params.get("targetKey"), now)
            return dict(action=action, targetKey=params["targetKey"])
        if action == "pause":
            return dict(action=action, state=queue.pause(conn, run_id, now))
        if action == "resume":
            return dict(action=action, state=queue.resume(conn, run_id, now))
        if action == "acquire":
            seconds = params.get("leaseSeconds")
            if type(seconds) is not int or not 1 <= seconds <= 86400:
                raise queue.QueueError("leaseSeconds must be 1..86400")
            until = (datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ") + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")
            held = conn.execute("SELECT target_key, ordinal, attempts FROM exploration_item WHERE run_id=? AND lease_token=? "
                                "AND status='running' AND lease_until>?", (run_id, params.get("token"), now)).fetchone()
            if held:   # the acquire took effect but its receipt was lost: hand back the same lease
                return dict(action=action, item=dict(targetKey=held["target_key"], ordinal=held["ordinal"],
                                                     attempt=held["attempts"], leaseToken=params["token"]))
            return dict(action=action, item=queue.acquire(conn, run_id, params.get("token"), now, until))
        if action == "commit":
            done = conn.execute("SELECT i.output_json FROM exploration_attempt a JOIN exploration_item i "
                                "ON i.run_id=a.run_id AND i.target_key=a.target_key "
                                "WHERE a.run_id=? AND a.target_key=? AND a.lease_token=? AND a.result=? AND i.status=?",
                                (run_id, params.get("targetKey"), params.get("token"), params.get("status"),
                                 params.get("status"))).fetchone()
            if done:   # already committed with this result, receipt lost
                if done['output_json'] != params.get('output'):
                    raise queue.QueueError('Committed output differs from retry')
                return dict(action=action, targetKey=params["targetKey"], status=params["status"])
            queue.commit_item(conn, run_id, params.get("targetKey"), params.get("token"), params.get("status"),
                              now, params.get("output"))
            return dict(action=action, targetKey=params["targetKey"], status=params["status"])
        return dict(action=action, state=queue.finalize(conn, run_id, now, params.get("budgetStopped", False)))

    response = queue.submit_request(conn, model.config["projectId"], request_id, digest([action, params]), run_id, respond)
    return dict(runId=run_id, response=response, progress=_progress(conn, run_id))


def inspect_run(model, entries, kind, operations, conn, run_id, start="0", size=100):
    """Read registered targets without advancing the queue or changing a run."""
    if (not isinstance(start, str) or not re.fullmatch(r"0|[1-9][0-9]{0,255}", start)
            or type(size) is not int or not 1 <= size <= 200):
        raise ValueError("Invalid inspection page")
    run = conn.execute("SELECT * FROM exploration_run WHERE run_id=?", (run_id,)).fetchone()
    if not run or run["project_id"] != model.config["projectId"]:
        raise queue.QueueError("Unknown run for this project")
    if run["snapshot_id"] != model.snapshot_id or run["profile_id"] != model.profile:
        raise queue.QueueError("Run snapshot or profile changed")
    first = explore(model, entries, kind, operations, size=1)
    if run["input_digest"] != first["plan"]["id"] or run["state"] == "stale":
        raise queue.QueueError("Run input changed")
    state = queue.progress(conn, run_id)
    offset, registered = int(start), int(state["enumerated"])
    if offset > registered:
        raise ValueError("Page starts beyond registered targets")
    count = min(size, registered - offset)
    rows = []
    if count:
        plan = first["plan"]
        cursor = dict(planId=plan["id"], revision=plan["revision"], nextOrdinal=start, exhausted=False)
        for item in explore(model, entries, kind, operations, cursor, count)["rows"]:
            stored = conn.execute("SELECT target_key,status,output_json FROM exploration_item "
                                  "WHERE run_id=? AND ordinal=?", (run_id, item["ordinal"])).fetchone()
            if not stored or stored["target_key"] != digest([plan["id"], item["ordinal"]]):
                raise queue.QueueError("Registered target is missing or inconsistent")
            rows.append(dict(item, targetKey=stored["target_key"], state=stored["status"],
                             output=json.loads(stored["output_json"]) if stored["output_json"] else None))
    end = offset + count
    return dict(runId=run_id, progress=_progress(conn, run_id), scope=json.loads(run["frozen_input_json"]), rows=rows,
                next=str(end) if end < registered else None, readOnly=True)


def compare_run(model, entries, kind, operations, conn, run_id, start='0', size=100):
    """Compare a frozen operation run to current inputs without advancing or reusing decisions."""
    if (not isinstance(start, str) or not re.fullmatch(r'0|[1-9][0-9]{0,255}', start)
            or type(size) is not int or not 1 <= size <= 200):
        raise ValueError('Invalid comparison page')
    run = conn.execute('SELECT * FROM exploration_run WHERE run_id=?', (run_id,)).fetchone()
    if not run or run['project_id'] != model.config['projectId']:
        raise queue.QueueError('Unknown run for this project')
    progress = _progress(conn, run_id)
    offset, registered = int(start), int(progress['enumerated'])
    if offset > registered:
        raise ValueError('Page starts beyond registered targets')
    try:
        current = explore(model, entries, kind, operations, size=1)
    except ValueError:
        current = None
    changed = (current is None or current['plan']['id'] != run['input_digest'] or
               (run['snapshot_id'], run['profile_id']) != (model.snapshot_id, model.profile))
    end = min(registered, offset + size)
    rows = conn.execute('SELECT ordinal,target_key,status FROM exploration_item WHERE run_id=? '
                        'AND (length(ordinal)>? OR (length(ordinal)=? AND ordinal>=?)) '
                        'ORDER BY length(ordinal),ordinal LIMIT ?', (run_id, len(start), len(start), start, end-offset))
    items = []
    for row in rows:
        ordinal = int(row['ordinal'])
        candidate = None
        if current is not None and ordinal < int(current['total']):
            candidate = skeleton_at(kind, current['operations'], ordinal)
        items.append(dict(ordinal=row['ordinal'], oldTargetKey=row['target_key'], oldStatus=row['status'],
                          status='stale' if changed or run['state'] == 'stale' else row['status'],
                          currentAtOrdinal=candidate))
    return dict(runId=run_id, previousScope=json.loads(run['frozen_input_json']),
                currentScope=None if current is None else dict(kind=kind, operations=current['operations'], plan=current['plan']),
                inputsChanged=changed, currentAvailable=current is not None, progress=progress, items=items,
                next=str(end) if end < registered else None, readOnly=True, evaluated=False, approved=False)


def explore(model, entries, kind, operation_ids, cursor=None, size=100):
    if kind not in KINDS:
        raise ValueError("Unknown skeleton kind")
    catalog = CombinationCatalog(model, entries)
    if catalog.errors:
        raise ValueError("Catalog contains invalid entries")
    catalog_ids = sorted(key for key in catalog.records if catalog.get(key, "OperationDefinition"))
    if (not isinstance(operation_ids, list) or any(not isinstance(key, str) or not catalog.get(key, "OperationDefinition")
                                                   for key in operation_ids)
            or len(set(operation_ids)) != len(operation_ids) or (not operation_ids and catalog_ids)):
        raise ValueError("Select distinct valid operation IDs")
    operations = sorted(operation_ids)
    # Bind cursors to the full catalog, snapshot, profile, selection and relation.
    plan = dict(id=digest([model.snapshot_id, model.profile, entries, operations, kind]), revision=1)
    if cursor is None:
        cursor = new_cursor(plan["id"], plan["revision"])
    elif not isinstance(cursor, dict) or set(cursor) != {"planId", "revision", "nextOrdinal", "exhausted"}:
        raise ValueError("Invalid cursor")
    total = skeleton_count(kind, len(operations))
    rows, next_cursor = page(plan, cursor, total,
                             lambda i: skeleton_at(kind, operations, i), size)
    for row in rows:
        members = row['value']
        row.update(symmetric=kind != 'ordered_pair',
                   repeatedOperationIds=sorted({op for op in members if members.count(op) > 1}),
                   expansionState='not_expanded',
                   unexpandedDimensions=['phase', 'instance', 'transaction', 'resource', 'conditions', 'time_window'])
    selected = set(operations)
    return dict(snapshotId=model.snapshot_id, profileId=model.profile, plan=plan, kind=kind,
                operations=operations, unselectedOperations=[key for key in catalog_ids if key not in selected],
                total=str(total), rows=rows, cursor=next_cursor, scope=scope_statement(len(operations)),
                status="skeletons_only", evaluated=False, approved=False)
