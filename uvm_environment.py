"""UVM environment view model (docs/55 9.4). Static candidates and run-scoped facts stay separate.

The run manifest accepted here is an interim, unreviewed input shape; the formal schema is
pending contract review (docs/55 section 8). Anything not stated is returned as "unknown".
"""
import re

UNKNOWN = "unknown"
CREATE = re.compile(r"^(?P<type>[A-Za-z_][\w:]*?)::type_id::create$")
STRING = re.compile(r'"((?:\\.|[^"\\])*)"')


def build_static(items):
    """Static class/construction/connection candidates from uvm_adapter rows. Never runtime facts."""
    classes = {}
    for row in items:
        if row["kind"] == "class":
            qualified = ".".join(filter(None, (row["scope"], row["name"])))
            classes[qualified] = dict(id=qualified, name=row["name"], base=row.get("base", ""),
                                      role=row.get("role"), span=row["span"], phases=[])
    by_name = {}
    for entry in classes.values():
        by_name.setdefault(entry["name"], []).append(entry)
    def owner(scope):
        parts = scope.split(".")
        for end in range(len(parts), 0, -1):
            if ".".join(parts[:end]) in classes:
                return classes[".".join(parts[:end])]
        return None
    constructions, connections = [], []
    for row in items:
        if row["kind"] == "function" and row["name"].endswith("_phase"):
            cls = classes.get(row["scope"])
            if cls:
                cls["phases"].append(dict(name=row["name"], span=row["span"]))
        elif row["kind"] == "call":
            cls = owner(row["scope"])
            if not cls:
                continue
            match = CREATE.match(row["name"])
            args = row.get("callArguments", "")
            if match:
                declared = match["type"]
                found = by_name.get(declared.split("::")[-1], [])
                names = STRING.findall(args)
                constructions.append(dict(
                    id="C%d" % (len(constructions) + 1), parent=cls["id"], instanceName=names[0] if names else None,
                    declaredType=declared, declaredClass=found[0]["id"] if len(found) == 1 else None,
                    span=row["span"], quality="static_candidate"))
            elif row["name"].endswith(".connect"):
                connections.append(dict(
                    id="N%d" % (len(connections) + 1), owner=cls["id"], phase=row["scope"].split(".")[-1],
                    fromPort=row["name"][:-len(".connect")], toPort=args.strip()[1:-1].strip() if args.startswith("(") else None,
                    span=row["span"], quality="static_candidate"))
    return dict(level="static_candidate", classes=classes, constructions=constructions, connections=connections)


def static_tree(static):
    """Candidate hierarchy by class. A cycle or an unresolved type is marked, not followed."""
    children = {}
    for c in static["constructions"]:
        children.setdefault(c["parent"], []).append(c)
    constructed = {c["declaredClass"] for c in static["constructions"] if c["declaredClass"]}
    def expand(class_id, name, trail):
        node = dict(classId=class_id, instanceName=name, quality="static_candidate", children=[])
        for c in children.get(class_id, []):
            if c["declaredClass"] is None:
                node["children"].append(dict(classId=None, instanceName=c["instanceName"], declaredType=c["declaredType"],
                                             quality=UNKNOWN, children=[], span=c["span"]))
            elif c["declaredClass"] in trail:
                node["children"].append(dict(classId=c["declaredClass"], instanceName=c["instanceName"],
                                             quality="cycle_not_expanded", children=[], span=c["span"]))
            else:
                child = expand(c["declaredClass"], c["instanceName"], trail | {c["declaredClass"]})
                child["span"] = c["span"]
                node["children"].append(child)
        return node
    return [expand(i, None, {i}) for i in static["classes"] if i in children and i not in constructed]


def build_runtime(static, manifest, run_id, snapshot_id, profile_id):
    """Run-scoped hierarchy. A run is mandatory; a manifest of another run/snapshot/profile is refused."""
    if not run_id:
        raise ValueError("run selection required for runtime information")
    if not isinstance(manifest, dict):
        raise ValueError("run manifest required")
    for key, want in (("runId", run_id), ("snapshotId", snapshot_id), ("profileId", profile_id)):
        if manifest.get(key) != want:
            raise ValueError("manifest %s does not match selection" % key)
    components, seen = [], set()
    for raw in manifest.get("components", []):
        path = raw.get("path")
        if not isinstance(path, str) or not path or path in seen:
            raise ValueError("component path missing or duplicated")
        seen.add(path)
        declared, actual = raw.get("declaredClass"), raw.get("actualClass")
        components.append(dict(
            path=path, declaredClass=declared or UNKNOWN, actualClass=actual or UNKNOWN,
            overridden=bool(actual and declared and actual != declared),
            activeMode=raw.get("activeMode") or UNKNOWN, quality="observed"))
    observed = manifest.get("connectionsObserved") is True
    connections = []
    for raw in manifest.get("connections", []):
        src, dst = raw.get("from"), raw.get("to")
        if src and dst:
            connections.append(dict(fromPort=src, toPort=dst, status="observed", candidates=[]))
        else:
            cands = [c for c in static["connections"]
                     if src and (src == c["fromPort"] or src.endswith("." + c["fromPort"]))]
            connections.append(dict(fromPort=src or UNKNOWN, toPort=dst or UNKNOWN, status="unresolved", candidates=cands))
    return dict(runId=run_id, snapshotId=snapshot_id, profileId=profile_id, components=components,
                connections=connections, connectionsObserved=observed,
                checkpoints=[dict(c) for c in manifest.get("checkpoints", []) if c.get("path") in seen])


def component_detail(static, runtime, path):
    """Declared/actual types, connections, phases and checkpoints of one runtime component."""
    comp = next((c for c in runtime["components"] if c["path"] == path), None)
    if comp is None:
        raise KeyError(path)
    cls = static["classes"].get(comp["declaredClass"])
    mine = [c for c in runtime["connections"]
            if c["fromPort"] == path or c["fromPort"].startswith(path + ".")
            or c["toPort"] == path or c["toPort"].startswith(path + ".")]
    if mine:
        link = "observed" if all(c["status"] == "observed" for c in mine) else "unresolved"
    else:
        link = "missing" if runtime["connectionsObserved"] else UNKNOWN
    return dict(path=path, declaredClass=comp["declaredClass"], actualClass=comp["actualClass"],
                overridden=comp["overridden"], activeMode=comp["activeMode"],
                phases=cls["phases"] if cls else [], connections=mine, connectionState=link,
                checkpoints=[c for c in runtime["checkpoints"] if c["path"] == path],
                source=cls["span"] if cls else None)
