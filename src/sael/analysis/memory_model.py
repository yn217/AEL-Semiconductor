"""Memory / SRAM data types (docs/42 §9.1). CANDIDATE contract: docs/42 §8 leaves schema/API undecided, so this is a
library plus schemas/memory-contract-candidate.schema.json; model_loader.load_memory_candidate wraps it. No API, DB or GUI link.

Nothing is inferred: an absent priority, latency or readResult is reported, never defaulted; 'unknown' stays 'unknown';
a collision rule on a write/write pair without a priority is flagged instead of picking a winner. Port kinds and the
vocabulary of the relation fields are not enumerated by the spec, so they are only required to be non-empty text.
"""
import re

KINDS = ("Memory", "MemoryPort", "CollisionRule")
READ_RESULTS = ("old", "new", "no_change", "undefined", "unknown")
FIELDS = {
    "Memory": ("depth", "width", "bankCount", "addressMapping", "initializationPolicy", "portRefs"),
    "MemoryPort": ("portKind", "domainRef", "acceptRule", "readLatency", "writeMaskGranularity"),
    "CollisionRule": ("portPair", "operationPair", "addressRelation", "maskRelation", "timingRelation",
                      "readResult", "writeResult", "priority"),
}
COMMON = ("id", "kind", "snapshotId", "profiles", "instancePath", "sourceAnchors")
ID = re.compile(r"[A-Z][A-Z0-9_-]*\Z")
PROFILE = re.compile(r"[A-Za-z0-9_.-]+\Z")


def _text(v):
    return isinstance(v, str) and bool(v)


def _count(v, minimum):
    return type(v) is int and v >= minimum


def _ids(v):
    return isinstance(v, list) and bool(v) and all(isinstance(x, str) and ID.match(x) for x in v) and len(set(v)) == len(v)


def check_record(record):
    """Findings [{code, id, field?}] for one record; an empty list means structurally well formed, not verified."""
    if not isinstance(record, dict):
        return [dict(code="NOT_AN_OBJECT")]
    rid = record.get("id")
    kind = record.get("kind")
    out = []

    def add(code, field=None):
        out.append(dict(code=code, id=rid if isinstance(rid, str) else None, **({"field": field} if field else {})))

    if kind not in KINDS:
        add("UNKNOWN_KIND", "kind")
        return out
    if not (isinstance(rid, str) and ID.match(rid)):
        add("BAD_ID", "id")
    if not _text(record.get("snapshotId")):
        add("SNAPSHOT_MISSING", "snapshotId")
    profiles = record.get("profiles")
    if not (isinstance(profiles, list) and profiles and all(isinstance(p, str) and PROFILE.match(p) for p in profiles)
            and len(set(profiles)) == len(profiles)):
        add("PROFILE_MISSING", "profiles")
    path = record.get("instancePath")
    if not (isinstance(path, list) and path and all(_text(p) for p in path)):
        add("INSTANCE_MISSING", "instancePath")
    anchors = record.get("sourceAnchors")
    if not (isinstance(anchors, list) and all(isinstance(a, str) and ID.match(a) for a in anchors)
            and len(set(anchors)) == len(anchors)):
        add("BAD_ANCHORS", "sourceAnchors")
    elif not anchors:
        add("ANCHOR_MISSING", "sourceAnchors")
    for field in FIELDS[kind]:
        if field not in record:
            add("FIELD_MISSING", field)
    for extra in sorted(set(record) - set(COMMON) - set(FIELDS[kind])):
        add("UNEXPECTED_FIELD", extra)
    {"Memory": _memory, "MemoryPort": _port, "CollisionRule": _rule}[kind](record, add)
    return out


def _memory(r, add):
    for field in ("depth", "width", "bankCount"):
        if field in r and not _count(r[field], 1):
            add("BAD_VALUE", field)
    for field in ("addressMapping", "initializationPolicy"):
        if field in r and not _text(r[field]):
            add("BAD_VALUE", field)
    if _count(r.get("depth"), 1) and _count(r.get("bankCount"), 1) and r["depth"] % r["bankCount"]:
        add("BANK_COUNT_NOT_DIVISOR", "bankCount")
    if "portRefs" in r and not _ids(r["portRefs"]):
        add("BAD_VALUE", "portRefs")


def _port(r, add):
    for field in ("portKind", "acceptRule"):
        if field in r and not _text(r[field]):
            add("BAD_VALUE", field)
    if "domainRef" in r and not (isinstance(r["domainRef"], str) and ID.match(r["domainRef"])):
        add("BAD_VALUE", "domainRef")
    if "readLatency" in r and not (_count(r["readLatency"], 0) or r["readLatency"] == "unknown"):
        add("BAD_VALUE", "readLatency")
    if "writeMaskGranularity" in r:
        g = r["writeMaskGranularity"]
        if not (_count(g, 1) or g in (None, "unknown")):
            add("BAD_VALUE", "writeMaskGranularity")


def _rule(r, add):
    pair = r.get("portPair")
    if "portPair" in r and not (isinstance(pair, list) and len(pair) == 2
                                and all(isinstance(x, str) and ID.match(x) for x in pair)):
        add("BAD_VALUE", "portPair")          # the same port twice is allowed (two accesses through one port)
    ops = r.get("operationPair")
    if "operationPair" in r and not (isinstance(ops, list) and len(ops) == 2 and all(_text(x) for x in ops)):
        add("BAD_VALUE", "operationPair")
    for field in ("addressRelation", "maskRelation", "timingRelation", "writeResult"):
        if field in r and not _text(r[field]):
            add("BAD_VALUE", field)
    if "readResult" in r and r["readResult"] not in READ_RESULTS:
        add("BAD_READ_RESULT", "readResult")
    if "priority" in r and not (r["priority"] is None or _text(r["priority"])):
        add("BAD_VALUE", "priority")
    if ops == ["write", "write"] and "priority" in r and r["priority"] in (None, "", "unknown"):
        add("PRIORITY_MISSING", "priority")   # MEM-D04: no winner is picked for overlapping writes


def check_model(records):
    """Per-record findings plus duplicate ids and port references (existence, snapshot, profile, instance scope)."""
    out, by_id = [], {}
    for r in list(records or []):
        out += check_record(r)
        if isinstance(r, dict) and isinstance(r.get("id"), str):
            if r["id"] in by_id:
                out.append(dict(code="DUPLICATE_ID", id=r["id"]))
            by_id.setdefault(r["id"], r)

    def ref(src, field, target_id):
        target = by_id.get(target_id)
        if target is None or target.get("kind") != "MemoryPort":
            out.append(dict(code="DANGLING_REF", id=src["id"], field=field, ref=target_id))
            return
        if target.get("snapshotId") != src.get("snapshotId"):
            out.append(dict(code="SNAPSHOT_MISMATCH", id=src["id"], field=field, ref=target_id))
        sp, tp = src.get("profiles"), target.get("profiles")
        if (isinstance(sp, list) and isinstance(tp, list) and all(isinstance(p, str) for p in sp + tp)
                and not set(sp) <= set(tp)):
            out.append(dict(code="PROFILE_MISMATCH", id=src["id"], field=field, ref=target_id))
        if target.get("instancePath") != src.get("instancePath"):
            out.append(dict(code="INSTANCE_MISMATCH", id=src["id"], field=field, ref=target_id))

    for r in by_id.values():
        field = {"Memory": "portRefs", "CollisionRule": "portPair"}.get(r.get("kind"))
        if field and isinstance(r.get(field), list):
            for p in r[field]:
                if isinstance(p, str):
                    ref(r, field, p)
    return out
