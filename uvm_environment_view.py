"""docs/55 9.4: snapshot-pinned read view of the UVM environment (static tab / run-scoped runtime tab).

Static rows are candidates; runtime rows need a selected run and a manifest of the same snapshot/profile.
Anything not established is "unknown", never a definite value. The manifest registration contract is pending
(docs/55 section 8), so the Core route passes no manifest and the runtime tab stays unknown.
"""
import uvm_environment as env


def _runtime(static, snapshot_id, profile_id, run_id, manifest):
    if not run_id:
        return dict(status="unknown", reason="run_required", components=[], connections=[], checkpoints=[])
    if manifest is None:
        return dict(status="unknown", reason="run_manifest_not_registered", runId=run_id,
                    components=[], connections=[], checkpoints=[])
    try:
        rt = env.build_runtime(static, manifest, run_id, snapshot_id, profile_id)
    except ValueError as error:
        return dict(status="rejected", reason=str(error), runId=run_id, components=[], connections=[], checkpoints=[])
    return dict(status="ok", reason=None, runId=run_id, components=rt["components"], connections=rt["connections"],
                connectionsObserved=rt["connectionsObserved"], checkpoints=rt["checkpoints"],
                details={c["path"]: env.component_detail(static, rt, c["path"]) for c in rt["components"]})


def read_view(snapshot_id, profile_id, source_id, items, run_id=None, manifest=None):
    static = env.build_static(items or [])
    classes = list(static["classes"].values())
    if not classes:
        return dict(snapshotId=snapshot_id, profileId=profile_id, sourceId=source_id, status="unknown",
                    reason="no UVM class in this source", static=dict(tree=[], classes=[], connections=[], constructions=[]),
                    runtime=_runtime(static, snapshot_id, profile_id, run_id, manifest))
    return dict(snapshotId=snapshot_id, profileId=profile_id, sourceId=source_id, status="ok", reason=None,
                static=dict(tree=env.static_tree(static), classes=classes, connections=static["connections"],
                            constructions=static["constructions"]),
                runtime=_runtime(static, snapshot_id, profile_id, run_id, manifest))
