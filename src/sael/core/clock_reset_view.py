"""Snapshot-pinned read view of the clock/reset domain matrix (docs/40 8.4). CANDIDATE contract, not a formal type.

Only stated values are used. A relation the records do not state is "unknown"; a crossing whose endpoints do not
name a clock (an object with a string "clockRef") is listed unassigned and never placed in a matrix cell. A link
is null unless the record declares it. No clock relation, priority or shared cycle is inferred.
"""
import clock_reset_model

KINDS = ("ClockDomain", "ClockRelation", "CrossingIntent")
UNKNOWN = "unknown"


def _text(value):
    return value if isinstance(value, str) and value and value != UNKNOWN else None


def _endpoint_clock(endpoint):
    return _text(endpoint.get("clockRef")) if isinstance(endpoint, dict) else None


def _unknown(snapshot_id, profile_id, reason, findings=()):
    return dict(snapshotId=snapshot_id, profileId=profile_id, status=UNKNOWN, reason=reason,
                clocks=[], cells=[], crossings=[], unassigned=[], findings=list(findings))


def read_view(snapshot_id, profile_id, records):
    records = [r for r in records if isinstance(r, dict) and r.get("kind") in KINDS]
    if not records:
        return _unknown(snapshot_id, profile_id, "ClockDomain/ClockRelation/CrossingIntent records are not stated")
    loaded = clock_reset_model.load_clock_reset_records(records, snapshot_id, profile_id)
    findings = [dict(code="rejected", id=r["id"], detail="; ".join(r["errors"])) for r in loaded["rejected"]]
    accepted = loaded["records"]
    domains = {_text(r["clockRef"]): r for r in accepted if r["kind"] == "ClockDomain" and _text(r["clockRef"])}
    if not accepted:
        return _unknown(snapshot_id, profile_id, "no record accepted for this snapshot/profile", findings)

    cells, relations, relation_ids = {}, {}, {}
    for r in accepted:
        if r["kind"] != "ClockRelation":
            continue
        a, b = _text(r["a"]), _text(r["b"])
        if not a or not b:
            findings.append(dict(code="relation-endpoint-unknown", id=r["id"], detail="a/b clock is not stated"))
            continue
        relation = _text(r["relation"]) if _text(r["relation"]) in ("sync", "async") else UNKNOWN
        key = tuple(sorted((a, b)))
        mode = str(r.get("mode", UNKNOWN))
        relations.setdefault(key, {}).setdefault(mode, set()).add(relation)
        relation_ids.setdefault((key, mode), []).append(r["id"])
        cell = cells.setdefault(f"{a}->{b}", dict(source=a, dest=b, relation=relation, crossingIds=[], findingCodes=[],
                                                  relationAnchors=[]))
        cell["relationAnchors"] = sorted(set(cell["relationAnchors"]) | {x["anchorId"] for x in r["sourceAnchors"]})

    conflicted = set()
    for key, by_mode in relations.items():
        for mode, values in by_mode.items():
            if len(values) > 1:
                conflicted.add(key)
                findings.append(dict(code="relation-conflict", id=", ".join(sorted(relation_ids[(key, mode)])),
                                     detail="conflicting relations declared for %s/%s in mode %s" % (key + (mode,))))

    def relation_of(a, b):
        by_mode = relations.get(tuple(sorted((a, b))), {})
        values = {v for group in by_mode.values() for v in group}
        return next(iter(values)) if len(values) == 1 else UNKNOWN

    for cell in cells.values():
        pair = tuple(sorted((cell["source"], cell["dest"])))
        cell["relation"] = relation_of(cell["source"], cell["dest"])
        cell["modeRelations"] = {mode: next(iter(values)) if len(values) == 1 else UNKNOWN
                                 for mode, values in relations[pair].items()}
        if pair in conflicted:
            cell["findingCodes"].append("relation-conflict")

    crossings, unassigned = [], []
    for r in accepted:
        if r["kind"] != "CrossingIntent":
            continue
        src, dst = _endpoint_clock(r["sourceEndpoint"]), _endpoint_clock(r["destinationEndpoint"])
        anchors = [x["anchorId"] for x in r.get("anchors", [])]
        item = dict(id=r["id"], sourceClock=src, destClock=dst,
                    transferKind=_text(r["transferKind"]) or UNKNOWN, syncMethod=_text(r["syncMethod"]) or UNKNOWN,
                    stages=r["stages"] if isinstance(r["stages"], int) and not isinstance(r["stages"], bool) else UNKNOWN,
                    relation=UNKNOWN, anchors=anchors,
                    links=dict(circuit="/".join(r["instancePath"]),
                               declaration=_text(domains[src]["sourceRef"]) if src in domains else None,
                               source=anchors[0] if anchors else None, evidence=None))
        if not src or not dst:
            unassigned.append(item)
            continue
        item["relation"] = relation_of(src, dst)
        cell = cells.setdefault(f"{src}->{dst}", dict(source=src, dest=dst, relation=item["relation"],
                                                      crossingIds=[], findingCodes=[], relationAnchors=[]))
        cell["crossingIds"].append(r["id"])
        crossings.append(item)
    for cell in cells.values():
        if cell["relation"] == UNKNOWN:
            cell["findingCodes"].append("relation-unknown")
    return dict(snapshotId=snapshot_id, profileId=profile_id, status="ok", reason=None,
                clocks=sorted(domains), cells=list(cells.values()), crossings=crossings,
                unassigned=unassigned, findings=findings)
