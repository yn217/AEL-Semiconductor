"""Read-only §7.2 bridge from candidate records and scoped §89 port evidence."""
from copy import deepcopy

from .interface_contract import analyze, from_candidate_records


def preview_interfaces(records, design, clause_links, *, snapshot_id, profile_id, solver_context=None):
    """Analyze candidate records using explicit port and clause links.

    design contains snapshotId, profileId and ports keyed by instanceRef/portRef
    in each row. clause_links maps clause IDs to endpointRef and domainRef.
    No association is inferred from similar names.
    """
    if not snapshot_id or not profile_id or not isinstance(design, dict):
        return dict(status="unknown", reason="SCOPE_UNDEFINED", results=[])
    if (design.get("snapshotId"), design.get("profileId")) != (snapshot_id, profile_id):
        return dict(status="stale", reason="DESIGN_SCOPE_MISMATCH", results=[])
    if any((r.get("baseSnapshotId"), r.get("profileId")) != (snapshot_id, profile_id) for r in records):
        return dict(status="stale", reason="RECORD_SCOPE_MISMATCH", results=[])
    model = from_candidate_records(deepcopy(records))
    ports, diagnostics = {}, []
    for row in design.get("ports", []):
        key = (row.get("instanceRef"), row.get("portRef"))
        if None in key or key in ports:
            return dict(status="unknown", reason="AMBIGUOUS_PORT_EVIDENCE", results=[])
        ports[key] = row.get("port") or {}
    for endpoint in model["endpoints"]:
        port = ports.get((endpoint.get("instanceRef"), endpoint.get("portRef")))
        width = (port or {}).get("width")
        if isinstance(width, dict):
            width = width.get("resolved")
        declared = endpoint.get("width")
        selection = endpoint.get("slice")
        valid = type(width) is int and width > 0
        if selection is not None:
            valid = (valid and isinstance(selection, dict) and type(selection.get("lsb")) is int
                     and type(selection.get("msb")) is int
                     and 0 <= selection["lsb"] <= selection["msb"] < width)
        if declared is not None and type(declared) is int and valid and declared != width:
            valid = False
        if not valid:
            endpoint.update(width=None, slice=None, selection="dynamic")
            diagnostics.append(dict(endpointRef=endpoint["id"], reason="port_width_or_slice_unknown"))
        else:
            endpoint["width"] = width
        actual_direction = (port or {}).get("direction")
        directions = {"input": "in", "output": "out", "in": "in", "out": "out", "inout": "inout",
                      "ArgumentDirection.In": "in", "ArgumentDirection.Out": "out",
                      "ArgumentDirection.InOut": "inout"}
        if actual_direction in directions:
            if directions.get(endpoint.get("direction")) != directions[actual_direction]:
                diagnostics.append(dict(endpointRef=endpoint["id"], reason="port_direction_differs"))
                endpoint["direction"] = None
        else:
            endpoint["direction"] = None
            diagnostics.append(dict(endpointRef=endpoint["id"], reason="port_direction_unknown"))
    for clause in model["clauses"]:
        link = (clause_links or {}).get(clause["id"]) or {}
        if link and (link.get("snapshotId"), link.get("profileId")) != (snapshot_id, profile_id):
            diagnostics.append(dict(clauseRef=clause["id"], reason="clause_link_scope_mismatch"))
            clause["endpointRef"], clause["domain"] = None, None
            continue
        if clause.get("endpointRef") and link.get("endpointRef") not in (None, clause["endpointRef"]):
            diagnostics.append(dict(clauseRef=clause["id"], reason="clause_endpoint_conflict"))
            clause["endpointRef"], clause["domain"] = None, None
            continue
        if not clause.get("endpointRef"):
            clause["endpointRef"] = link.get("endpointRef")
        if not clause.get("domain"):
            clause["domain"] = link.get("domainRef")
    model["solverContext"] = solver_context
    output = analyze(model)
    return dict(status="analyzed", diagnostics=diagnostics, **output)
