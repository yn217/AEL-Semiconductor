"""Strict, read-only SVG diagram adapter with stable element IDs."""
import re
import math
import xml.etree.ElementTree as ET

SVG = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG)
MAX_BYTES = 4 * 1024**2
TAGS = frozenset("svg g path rect circle ellipse line polyline polygon text tspan defs marker clipPath".split())
ATTRS = frozenset("""id viewBox width height x y x1 y1 x2 y2 cx cy r rx ry d points
    fill stroke stroke-width stroke-linecap stroke-linejoin stroke-dasharray opacity
    fill-opacity stroke-opacity transform font-size font-family font-weight text-anchor
    dominant-baseline marker-start marker-mid marker-end markerWidth markerHeight
    refX refY orient markerUnits clip-path preserveAspectRatio""".split())
STYLE = frozenset("fill stroke stroke-width stroke-linecap stroke-linejoin stroke-dasharray opacity fill-opacity stroke-opacity font-size font-family font-weight text-anchor dominant-baseline marker-start marker-mid marker-end".split())
ID = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]{0,255}\Z")
REF = re.compile(r"url\(#([A-Za-z_][A-Za-z0-9_.-]{0,255})\)\Z")


def read(source):
    with source.path.open("rb") as stream:
        source.check(stream)
        raw = stream.read(min(source.stamp[2] + 1, MAX_BYTES + 1))
        source.check(stream)
    if len(raw) > MAX_BYTES:
        raise ValueError("SVG exceeds 4 MiB")
    text = raw.decode("utf-8-sig")
    if "\0" in text or re.search(r"<!DOCTYPE|<!ENTITY|<\?(?!xml\s)", text, re.I):
        raise ValueError("SVG declarations are forbidden")
    root = ET.fromstring(text)
    if root.tag != "{" + SVG + "}svg" or "viewBox" not in root.attrib:
        raise ValueError("SVG namespace and viewBox required")
    try:
        box = [float(n) for n in re.split(r"[ ,]+", root.attrib["viewBox"].strip())]
        if len(box) != 4 or not all(math.isfinite(n) and abs(n) <= 1e9 for n in box) or min(box[2:]) <= 0:
            raise ValueError()
    except ValueError:
        raise ValueError("Invalid SVG viewBox") from None
    ids, references, count = set(), set(), 0
    dependencies = {}
    stack = [(root, 0, None)]
    while stack:
        element, depth, owner = stack.pop()
        count += 1
        if count > 20000 or depth > 64:
            raise ValueError("SVG complexity exceeds limit")
        if not isinstance(element.tag, str) or not element.tag.startswith("{" + SVG + "}"):
            raise ValueError("Foreign SVG element")
        tag = element.tag.split("}", 1)[1]
        if tag not in TAGS:
            raise ValueError("Unsupported SVG element: " + tag)
        style = element.attrib.pop("style", "")
        for declaration in style.split(";"):
            if not declaration.strip():
                continue
            key, sep, value = declaration.partition(":")
            if not sep or key.strip() not in STYLE:
                raise ValueError("Unsupported SVG style")
            element.set(key.strip(), value.strip())
        element_id = element.attrib.get("id")
        if element_id is not None:
            if not ID.fullmatch(element_id) or element_id in ids:
                raise ValueError("Invalid or duplicate SVG ID")
            ids.add(element_id)
            dependencies.setdefault(element_id, set())
            if owner is not None:
                dependencies[owner].add(element_id)
            owner = element_id
        for key, value in element.attrib.items():
            if key not in ATTRS or len(value) > 65536:
                raise ValueError("Unsupported SVG attribute: " + key)
            if key == "id":
                continue
            elif key in {"fill", "stroke", "marker-start", "marker-mid", "marker-end", "clip-path"}:
                ref = REF.fullmatch(value)
                if ref:
                    references.add(ref[1])
                    if owner is not None:
                        dependencies[owner].add(ref[1])
                elif not re.fullmatch(r"(?:#[0-9a-fA-F]{3,8}|[A-Za-z]+)", value):
                    raise ValueError("Unsupported SVG paint or reference")
            elif not re.fullmatch(r"[A-Za-z0-9.,+%() _\-]*", value):
                raise ValueError("Unsafe SVG attribute value")
        stack.extend((child, depth + 1, owner) for child in element)
    if references - ids:
        raise ValueError("Missing SVG reference")
    # Resource references can recurse through descendants, including forward
    # references. Reject cycles before the browser imports the drawing.
    incoming = dict.fromkeys(ids, 0)
    for targets in dependencies.values():
        for target in targets:
            incoming[target] += 1
    ready = [key for key, degree in incoming.items() if degree == 0]
    visited = 0
    while ready:
        key = ready.pop()
        visited += 1
        for target in dependencies[key]:
            incoming[target] -= 1
            if incoming[target] == 0:
                ready.append(target)
    if visited != len(ids):
        raise ValueError("Cyclic SVG reference")
    return ET.tostring(root, encoding="unicode"), ids


def element_mapping(view, ids):
    """Separate registered elements from IDs absent in the current drawing."""
    mapped, missing, seen = [], [], set()
    for item in view.get("elements", []):
        eid = item["elementId"]
        if eid in seen:
            raise ValueError("Duplicate diagram element: " + eid)
        seen.add(eid)
        (mapped if eid in ids else missing).append(eid)
    return mapped, missing


def target(model, artifact, element_id):
    """Version-pinned selection target (candidate contract, not an adopted protocol)."""
    view = model.records[artifact]["diagramView"]
    return dict(diagramId=artifact, viewId=view.get("viewId"), elementId=element_id,
                revision=model.records[artifact]["revision"], contentHash=model.sources[artifact].hash,
                snapshotId=model.snapshot_id, profileId=model.profile, contractVersion="diagram-selection-1")


def resolve_targets(model, artifact, targets):
    """Classify external targets; only the current revision and hash resolve to links."""
    current = target(model, artifact, "")
    view = model.records[artifact]["diagramView"]
    known = {item["elementId"] for item in view["elements"]}
    out = dict(resolved=[], missing=[], versionMismatch=[], foreignDiagram=[], stale=artifact in model.stale)
    svg_ids = None
    for item in targets:
        pin = (item.get("diagramId"), item.get("viewId"))
        if pin != (current["diagramId"], current["viewId"]):
            out["foreignDiagram"].append(item)
        elif out["stale"] or any(item.get(k) != current[k] for k in
                                 ("revision", "contentHash", "snapshotId", "profileId", "contractVersion")):
            out["versionMismatch"].append(item)
        elif item.get("elementId") not in known:
            out["missing"].append(item)
        else:
            if svg_ids is None:
                _, svg_ids = read(model.sources[artifact])
            if item["elementId"] not in svg_ids:
                out["missing"].append(item)
            else:
                out["resolved"].append(dict(target=item, links=links(model, artifact, item["elementId"])))
    return out


def targets_for_anchors(model, artifact, anchor_ids):
    """Resolve source anchors to current, registered SVG selection targets."""
    record = model.records.get(artifact, {})
    if record.get('artifactKind') != 'diagram' or not record.get('diagramView') or artifact not in model.sources:
        raise ValueError('registered diagram unavailable')
    if (not isinstance(anchor_ids, (list, tuple)) or not anchor_ids or len(anchor_ids) > 128
            or any(not isinstance(a, str) or not a for a in anchor_ids)
            or len(set(anchor_ids)) != len(anchor_ids)):
        raise ValueError('1-128 distinct anchor IDs required')
    if artifact in model.stale:
        return dict(status='stale', targets=[], unresolved=list(anchor_ids), unmapped=[])
    _, svg_ids = read(model.sources[artifact])
    wanted = set(anchor_ids)
    resolved = {a for a in wanted if a in model.resolved and model.records.get(a, {}).get('kind') == 'Anchor'}
    found, targets = set(), []
    for element in record['diagramView']['elements']:
        eid = element['elementId']
        matches = sorted(resolved.intersection(element.get('anchorIds', [])))
        if matches and eid in svg_ids:
            found.update(matches)
            targets.append(dict(target=target(model, artifact, eid), anchorIds=matches))
    return dict(status='resolved', targets=targets, unresolved=sorted(wanted - resolved),
                unmapped=sorted(resolved - found))


def links(model, artifact, element_id=None):
    view = model.records[artifact]["diagramView"]
    result = []
    if element_id is not None:
        items = getattr(model, "diagram_link_indexes", None)
        if items is None:
            items = model.diagram_link_indexes = {}
        if artifact not in items:
            items[artifact] = {item["elementId"]: item for item in view["elements"]}
        selected = items[artifact].get(element_id)
        if not selected:
            return []
        entries = [selected]
    else:
        entries = view["elements"]
    for item in entries:
        if element_id is not None and item["elementId"] != element_id:
            continue
        anchors = []
        for aid in item["anchorIds"]:
            anchor = model.records.get(aid, {})
            if aid in model.resolved:
                anchors.append(dict(id=aid, artifactId=anchor["artifact"],
                                    span=model.anchor_spans[aid]))
        result.append(dict(elementId=item["elementId"], anchors=anchors,
                           unresolvedAnchorIds=[aid for aid in item["anchorIds"] if aid not in model.resolved],
                           requirementIds=item["requirementIds"]))
    return result
