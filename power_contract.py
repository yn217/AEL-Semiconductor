"""Read-only power-domain view model (docs/47 9.4). No schema or API is finalized here."""
UNKNOWN = "unknown"
NOT_APPLICABLE = "notApplicable"
STATE_FIELDS = ("supplyStatus", "clockPolicy", "resetPolicy")
PALETTE = 8


def _value(record, field):
    if field not in record or record[field] is None or record[field] == "":
        return UNKNOWN
    return record[field]


def _order(steps, diagnostics):
    ids = {s["id"] for s in steps}
    after, indegree = {i: [] for i in ids}, {i: 0 for i in ids}
    for step in steps:
        for dep in step.get("after") or []:
            if dep not in ids:
                diagnostics.append({"rule": "unknown-reference", "target": step["id"],
                                    "message": "順序の参照先 %s が存在しません。" % dep})
                continue
            after[dep].append(step["id"])
            indegree[step["id"]] += 1
    ready = sorted(i for i, n in indegree.items() if n == 0)
    out = []
    while ready:
        current = ready.pop(0)
        out.append(current)
        for nxt in after[current]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                ready.append(nxt)
        ready.sort()
    cyclic = sorted(ids - set(out))
    if cyclic:
        diagnostics.append({"rule": "order-cycle", "target": ",".join(cyclic),
                            "message": "順序が循環しています。確定順序は表示しません。"})
    return out, set(cyclic)


def build_view(contract, snapshot_id, profile_id):
    """Build state and sequence tables pinned to one snapshot/profile."""
    if contract.get("snapshotId") != snapshot_id or contract.get("profileId") != profile_id:
        raise ValueError("snapshot/profile mismatch")
    diagnostics, domains, states = [], [], []
    for index, domain in enumerate(contract.get("domains") or []):
        domains.append({"id": domain["id"], "label": domain.get("name") or domain["id"],
                        "colorIndex": index % PALETTE})
        for state in domain.get("states") or []:
            row = {"id": state["id"], "domainId": domain["id"], "domainLabel": domains[-1]["label"],
                   "colorIndex": index % PALETTE, "anchor": state.get("anchor")}
            for field in STATE_FIELDS:
                row[field] = _value(state, field)
                if row[field] == UNKNOWN:
                    diagnostics.append({"rule": "unknown-value", "target": state["id"],
                                        "message": "%s は未定義です。補完しません。" % field})
            states.append(row)
    by_id = {d["id"]: d for d in domains}
    steps = contract.get("steps") or []
    order, cyclic = _order(steps, diagnostics)
    position = {sid: n for n, sid in enumerate(order)}
    sequence = []
    for step in sorted(steps, key=lambda s: (s["id"] in cyclic, position.get(s["id"], 0), s["id"])):
        domain = by_id.get(step.get("domain"))
        if domain is None:
            diagnostics.append({"rule": "unknown-reference", "target": step["id"],
                                "message": "domain が未定義です。"})
        sequence.append({"id": step["id"], "action": _value(step, "action"),
                         "domainId": step.get("domain") or UNKNOWN,
                         "domainLabel": domain["label"] if domain else UNKNOWN,
                         "colorIndex": domain["colorIndex"] if domain else None,
                         "after": list(step.get("after") or []), "anchor": step.get("anchor"),
                         "orderStatus": "cycle" if step["id"] in cyclic else "ordered"})
    evidence = []
    for item in contract.get("evidence") or []:
        current = item.get("snapshotId") == snapshot_id and item.get("profileId") == profile_id
        evidence.append({"id": item["id"], "kind": item.get("kind", UNKNOWN),
                         "status": "current" if current else "stale"})
    return {"snapshotId": snapshot_id, "profileId": profile_id, "domains": domains,
            "states": states, "sequence": sequence, "evidence": evidence, "diagnostics": diagnostics}
