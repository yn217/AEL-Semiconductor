"""Paged manual operation skeletons from a snapshot-bound candidate catalog."""
from combination_catalog import CombinationCatalog
from exploration_plan import KINDS, new_cursor, page, scope_statement, skeleton_at, skeleton_count
from integer_partitions import digest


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
