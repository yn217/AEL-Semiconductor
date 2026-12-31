"""docs/47 §9.1 power contract data types (CANDIDATE; schemas/power-contract-candidate.schema.json).

Library only: no record.schema.json/API change. Nothing is inferred: a missing fact is `unknown`, not a default
power sequence, and unresolved references or stale snapshot/profile are reported rather than repaired.
"""

from sael.project.resources import RESOURCE_ROOT
import json
from collections import Counter
from pathlib import Path

import evaluation_window

LIST_REFS = {"PowerDomain": {"stateRefs": "PowerState", "retentionRefs": "Retention", "isolationRefs": "Isolation"}}
SCHEMA_PATH = RESOURCE_ROOT / "contracts" / "schemas" / "power-contract-candidate.schema.json"
_validator = None


def _schema_validator():
    global _validator
    if _validator is None:
        from jsonschema import Draft202012Validator
        _validator = Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))
    return _validator


def validate_record(record):
    """Schema findings for one record; an empty list means structurally valid."""
    return [dict(code="SCHEMA", path="/".join(str(p) for p in e.absolute_path), message=e.message)
            for e in _schema_validator().iter_errors(record)]


def unknown_facts(record):
    """Fact fields that are not specified; callers must show these as unknown/not_applicable, never as a value."""
    out = []
    for name, value in record.items():
        if isinstance(value, dict) and value.get("status") in ("unknown", "not_applicable"):
            out.append((name, value["status"]))
        elif name == "guards" and isinstance(value, list):
            out += [("guards[%d]" % i, g["status"]) for i, g in enumerate(value) if g.get("status") != "specified"]
        elif name == "steps" and isinstance(value, list):
            out += [("steps[%d].action" % i, s["action"]["status"]) for i, s in enumerate(value)
                    if s.get("action", {}).get("status") != "specified"]
            out += [("steps[%d].after" % i, s["after"]["status"]) for i, s in enumerate(value)
                    if isinstance(s.get("after"), dict) and s["after"].get("status") in ("unknown", "not_applicable")]
    return out


def _ids(value):
    return value if isinstance(value, list) else []


def check_bundle(records, snapshot_id, profile_id, anchors=None, instances=None):
    """Cross-record findings: schema, duplicate IDs, snapshot/profile mismatch, dangling or kind-mismatched refs.

    anchors/instances are the known anchor and instance IDs; without them, anchorRefs/instanceRefs cannot resolve.
    """
    records = list(records)
    findings, by_id, valid, duplicates = [], {}, [], set()
    for rec in records:
        rid = rec.get("id") if isinstance(rec, dict) else None
        errors = validate_record(rec)
        findings += [dict(f, id=rid) for f in errors]
        if errors or not isinstance(rid, str):
            continue
        valid.append(rec)
        if rid in by_id:
            findings.append(dict(code="DUPLICATE_ID", id=rid))
            duplicates.add(rid)
        by_id.setdefault(rid, rec)
        if rec.get("snapshotId") != snapshot_id:
            findings.append(dict(code="SNAPSHOT_MISMATCH", id=rid, expected=snapshot_id, actual=rec.get("snapshotId")))
        if rec.get("profileId") != profile_id:
            findings.append(dict(code="PROFILE_MISMATCH", id=rid, expected=profile_id, actual=rec.get("profileId")))
    for rid in duplicates:
        by_id.pop(rid, None)
    # A stale record is reported above but cannot satisfy a current reference.
    by_id = {rid: rec for rid, rec in by_id.items()
             if rec.get("snapshotId") == snapshot_id and rec.get("profileId") == profile_id}
    for rec in valid:
        if rec.get("snapshotId") != snapshot_id or rec.get("profileId") != profile_id:
            continue
        kind = rec.get("kind")
        for ref in _ids(rec.get("sourceAnchorRefs")):
            if anchors is None or ref not in anchors:
                findings.append(dict(code="UNRESOLVED_ANCHOR", id=rec.get("id"), ref=ref))
        for ref in _ids(rec.get("instanceRefs")):
            if instances is None or ref not in instances:
                findings.append(dict(code="UNRESOLVED_INSTANCE", id=rec.get("id"), ref=ref))
        refs =[(f, rec.get(f), want) for f, want in LIST_REFS.get(kind, {}).items()]
        if kind == "PowerTransition":
            refs += [(f, rec.get(f), "PowerState") for f in ("from", "to")]
            steps = [s.get("stepId") for s in rec.get("steps", []) if isinstance(s, dict)]
            for sid, count in Counter(steps).items():
                if count < 2:
                    continue
                findings.append(dict(code="DUPLICATE_STEP", id=rec.get("id"), stepId=sid))
            edges = [dict(before=dep, after=s["stepId"]) for s in rec.get("steps", []) if isinstance(s, dict)
                     for dep in _ids(s.get("after"))]
            for cycle in find_cycles(edges):
                findings.append(dict(code="STEP_CYCLE", id=rec.get("id"), cycle=cycle))
            for s in rec.get("steps", []):
                for dep in _ids(s.get("after")) if isinstance(s, dict) else []:
                    if dep not in steps:
                        findings.append(dict(code="DANGLING_STEP", id=rec.get("id"), field="steps.after", ref=dep))
        for field, value, want in refs:
            for ref in value if isinstance(value, list) else [value]:
                if not isinstance(ref, str):
                    continue
                target = by_id.get(ref)
                if target is None:
                    findings.append(dict(code="DANGLING_REF", id=rec.get("id"), field=field, ref=ref))
                elif target.get("kind") != want:
                    findings.append(dict(code="KIND_MISMATCH", id=rec.get("id"), field=field, ref=ref, expected=want))
    return findings


# docs/47 §9.2 power-sequence analysis rules. Constraints come only from orderings the spec states (`order`); a role
# with no event, an unordered pair, or an undeclared in-flight expectation is `unknown`. UPF evidence and measured
# evidence are kept as separate lists and never merged into one verdict.
ROLES = ("isolation", "save", "clock_stop", "power_off", "power_good", "restore", "reset", "accept_resume")
IN_FLIGHT = ("drain", "abort", "retain")


def _label(item):
    return {key: item[key] for key in ("id", "anchorRef", "span") if key in item}


def extract_constraints(spec):
    """Stated ordering constraints between role-bearing events, plus findings for refs that cannot be resolved."""
    entries = [e for e in spec.get("events", []) if isinstance(e, dict) and isinstance(e.get("id"), str)]
    counts = Counter(e["id"] for e in entries)
    events = {e["id"]: e for e in entries if counts[e["id"]] == 1}
    constraints = []
    findings = [dict(code="DUPLICATE_EVENT", id=key) for key, count in counts.items() if count > 1]
    for edge in spec.get("order", []):
        a, b = events.get(edge.get("before")), events.get(edge.get("after"))
        if a is None or b is None:
            findings.append(dict(code="UNRESOLVED_REF", before=edge.get("before"), after=edge.get("after"),
                                 **{k: edge[k] for k in ("anchorRef", "span") if k in edge}))
            continue
        role_a, role_b = a.get("role"), b.get("role")
        if role_a not in ROLES or role_b not in ROLES:
            findings.append(dict(code="UNKNOWN_ROLE", before=a["id"], after=b["id"]))
            continue
        constraints.append(dict(before=a["id"], after=b["id"], beforeRole=role_a, afterRole=role_b,
                                **{k: edge[k] for k in ("anchorRef", "span") if k in edge}))
    return constraints, findings


def find_cycles(constraints):
    """One representative cycle (list of event ids) per distinct node set; contradictory orders are never resolved."""
    graph = {}
    for c in constraints:
        graph.setdefault(c["before"], []).append(c["after"])
        graph.setdefault(c["after"], [])
    color, path, positions, cycles, seen = {}, [], {}, [], set()
    for root in graph:
        if color.get(root, 0):
            continue
        color[root] = 1
        positions[root] = len(path)
        path.append(root)
        frames = [(root, iter(graph[root]))]
        while frames:
            node, edges = frames[-1]
            nxt = next(edges, None)
            if nxt is None:
                frames.pop()
                path.pop()
                positions.pop(node)
                color[node] = 2
            elif color.get(nxt, 0) == 0:
                color[nxt] = 1
                positions[nxt] = len(path)
                path.append(nxt)
                frames.append((nxt, iter(graph[nxt])))
            elif color[nxt] == 1:
                cycle = path[positions[nxt]:]
                key = frozenset(cycle)
                if key not in seen:
                    seen.add(key)
                    cycles.append(cycle + [nxt])
    return cycles


def in_flight_expectations(spec):
    """Per-transaction expectation; a missing/unknown value stays `unknown` (not defaulted to drain)."""
    out = []
    for item in spec.get("inFlight", []):
        expect = item.get("expect")
        out.append(dict(_label(item), expect=expect if expect in IN_FLIGHT else "unknown"))
    return out


def evidence_report(spec):
    """UPF and measured evidence stay separate; evidence from another snapshot/profile is stale, never current."""
    report = {}
    for kind in ("upf", "measured"):
        items = []
        for item in spec.get("evidence", {}).get(kind, []):
            stale = item.get("snapshot") != spec.get("snapshot") or item.get("profile") != spec.get("profile")
            items.append(dict(_label(item), status="stale" if stale else "current"))
        report[kind] = items
    return report


def analyze(spec):
    """status: conflict (cycle) > unknown (insufficient grounds) > determined. Roles without events are listed, not invented."""
    constraints, findings = extract_constraints(spec)
    cycles = find_cycles(constraints)
    present = {e.get("role") for e in spec.get("events", []) if isinstance(e, dict)}
    missing = [r for r in ROLES if r not in present]
    ordered = {c["beforeRole"] for c in constraints} | {c["afterRole"] for c in constraints}
    unordered = [r for r in ROLES if r in present and r not in ordered]
    flights = in_flight_expectations(spec)
    unknown = bool(missing or unordered or findings or not constraints or not flights
                   or any(f["expect"] == "unknown" for f in flights))
    status = "conflict" if cycles else "unknown" if unknown else "determined"
    return dict(status=status, constraints=constraints, cycles=cycles, findings=findings, missingRoles=missing, unorderedRoles=unordered,
                inFlight=flights, evidence=evidence_report(spec),
                snapshot=spec.get("snapshot"), profile=spec.get("profile"))


# Read-only power-domain view model (docs/47 9.4). No schema or API is finalized here.
UNKNOWN = "unknown"
NOT_APPLICABLE = "notApplicable"
STATE_FIELDS = ("supplyStatus", "clockPolicy", "resetPolicy")
PALETTE = 8
LAYERS = ("spec_intent", "rtl_extraction", "verification_plan", "execution_evidence")


def _value(record, field):
    if field not in record or record[field] is None or record[field] == "":
        return UNKNOWN
    return record[field]


def _order(steps, diagnostics):
    """Ordered step IDs, and cyclic IDs. IDs are ordered only when stated edges fix one total order over all steps."""
    ids = {s["id"] for s in steps}
    if len(ids) != len(steps):
        raise ValueError("Duplicate power step ID")
    after, indegree, edges = {i: [] for i in ids}, {i: 0 for i in ids}, []
    for step in steps:
        for dep in step.get("after") or []:
            indegree[step["id"]] += 1
            if dep not in ids:
                diagnostics.append({"rule": "unknown-reference", "target": step["id"],
                                    "message": "順序の参照先 %s が存在しません。" % dep})
                continue
            after[dep].append(step["id"])
            edges.append(dict(before=dep, after=step["id"]))
    cyclic = {node for cycle in find_cycles(edges) for node in cycle}
    if cyclic:
        diagnostics.append({"rule": "order-cycle", "target": ",".join(sorted(cyclic)),
                            "message": "順序が循環しています。確定順序は表示しません。"})
    ready = [i for i in ids - cyclic if indegree[i] == 0]
    out = []
    while len(ready) == 1:
        current = ready.pop()
        out.append(current)
        for nxt in after[current]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0 and nxt not in cyclic:
                ready.append(nxt)
    if cyclic or len(out) != len(ids):
        return [], cyclic
    return out, cyclic


def build_view(contract, snapshot_id, profile_id, window=None):
    """Build state and sequence tables pinned to one snapshot/profile; evidence is judged against `window` if given."""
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
    for step in sorted(steps, key=lambda s: (2 if s["id"] in cyclic else 0 if s["id"] in position else 1,
                                             position.get(s["id"], 0), s["id"])):
        sid = step["id"]
        domain = by_id.get(step.get("domain"))
        if domain is None:
            diagnostics.append({"rule": "unknown-reference", "target": sid, "message": "domain が未定義です。"})
        if sid in cyclic:
            status = "cycle"
        elif sid in position:
            status = "ordered"
        else:
            status = "unknown"
            diagnostics.append({"rule": "order-unknown", "target": sid,
                                "message": "順序の根拠が仕様にないため未判定です。番号を付けません。"})
        sequence.append({"id": sid, "action": _value(step, "action"),
                         "domainId": step.get("domain") or UNKNOWN,
                         "domainLabel": domain["label"] if domain else UNKNOWN,
                         "colorIndex": domain["colorIndex"] if domain else None,
                         "after": list(step.get("after") or []), "anchor": step.get("anchor"),
                         "orderStatus": status,
                         "orderNumber": position[sid] + 1 if status == "ordered" else None})
    evidence = []
    for item in contract.get("evidence") or []:
        current = item.get("snapshotId") == snapshot_id and item.get("profileId") == profile_id
        layer = item.get("layer")
        row = {"id": item["id"], "kind": item.get("kind", UNKNOWN), "status": "current" if current else "stale",
               "layer": layer if layer in LAYERS else UNKNOWN, "anchorRef": item.get("anchorRef"),
               "source": item.get("source") or UNKNOWN, "environment": item.get("environment") or UNKNOWN}
        if window is not None:
            ok, why = evaluation_window.judge(item, window)
            row["windowStatus"] = "applicable" if ok else "not_applicable"
            if not ok:
                row["windowReason"] = why
                diagnostics.append({"rule": "evaluation-window", "target": item["id"], "message": why})
        evidence.append(row)
    return {"snapshotId": snapshot_id, "profileId": profile_id, "domains": domains,
            "evaluationResults": None if window is None else evaluation_window.report_for(
                contract.get("evidence") or [], window, snapshot_id, profile_id,
                snapshot_field="snapshotId", profile_field="profileId"),
            "evaluationWindow": None if window is None else {k: window.get(k) for k in ("id", "key", "fixed", "missing")},
            "states": states, "sequence": sequence, "evidence": evidence, "diagnostics": diagnostics}
