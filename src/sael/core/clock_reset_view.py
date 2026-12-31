"""Snapshot-pinned read view of the clock/reset domain matrix (docs/40 8.4). CANDIDATE contract, not a formal type.

Only stated values are used. A relation the records do not state is "unknown"; a crossing whose endpoints do not
name a clock (an object with a string "clockRef") is listed unassigned and never placed in a matrix cell. A link
is null unless the record declares it. No clock relation, priority or shared cycle is inferred.
"""
import clock_reset_model
from collections import defaultdict

KINDS = ("ClockDomain", "ClockRelation", "ResetDomain", "CrossingIntent")
UNKNOWN = "unknown"


def _text(value):
    return value if isinstance(value, str) and value and value != UNKNOWN else None


def _endpoint_clock(endpoint):
    return _text(endpoint.get("clockRef")) if isinstance(endpoint, dict) else None


def _unknown(snapshot_id, profile_id, reason, findings=()):
    return dict(snapshotId=snapshot_id, profileId=profile_id, status=UNKNOWN, reason=reason,
                clocks=[], resets=[], cells=[], crossings=[], unassigned=[], findings=list(findings))


def read_view(snapshot_id, profile_id, records):
    records = [r for r in records if isinstance(r, dict) and r.get("kind") in KINDS]
    if not records:
        return _unknown(snapshot_id, profile_id, "ClockDomain/ClockRelation/CrossingIntent records are not stated")
    loaded = clock_reset_model.load_clock_reset_records(records, snapshot_id, profile_id)
    findings = [dict(code="rejected", id=r["id"], detail="; ".join(r["errors"])) for r in loaded["rejected"]]
    accepted = []
    for record in loaded["records"]:
        if record["reviewState"] == "rejected":
            findings.append(dict(code="review-rejected", id=record["id"], detail="rejected record excluded from domain view"))
        else:
            accepted.append(record)
    clock_paths = defaultdict(set)
    for r in accepted:
        if r['kind'] == 'ClockDomain' and _text(r['clockRef']):
            clock_paths[r['clockRef']].add(tuple(r['instancePath']))

    def clock_key(ref, record):
        # Identical local names in different instances are distinct clocks.
        if ref and len(clock_paths[ref]) > 1:
            return '/'.join(record['instancePath']) + '::' + ref
        return ref

    domains = {clock_key(r['clockRef'], r): r for r in accepted if r['kind'] == 'ClockDomain' and _text(r['clockRef'])}
    if not accepted:
        return _unknown(snapshot_id, profile_id, "no record accepted for this snapshot/profile", findings)

    # Reset intent remains distinct from clock relationships and crossing evidence.
    resets = []
    for r in accepted:
        if r["kind"] != "ResetDomain":
            continue
        targets = [clock_key(ref, r) for ref in r['targetClockRefs']]
        resets.append(dict(id=r["id"], signalRef=_text(r["signalRef"]) or UNKNOWN,
                           polarity=r["polarity"], assertion=r["assertion"], deassertion=r["deassertion"],
                           targetClockRefs=targets, unresolvedClockRefs=[c for c in targets if c not in domains],
                           syncStages=r["syncStages"], minWidth=r["minWidth"], releaseCondition=r["releaseCondition"],
                           reviewState=r["reviewState"], anchors=[a["anchorId"] for a in r["anchors"]]))

    cells, relations, relation_ids, relation_evidence = {}, {}, {}, {}
    for r in accepted:
        if r["kind"] != "ClockRelation":
            continue
        a, b = (clock_key(_text(r[k]), r) for k in ('a', 'b'))
        if not a or not b:
            findings.append(dict(code="relation-endpoint-unknown", id=r["id"], detail="a/b clock is not stated"))
            continue
        relation = _text(r["relation"]) if _text(r["relation"]) in ("sync", "async") else UNKNOWN
        key = tuple(sorted((a, b)))
        mode = str(r.get("mode", UNKNOWN))
        relations.setdefault(key, {}).setdefault(mode, set()).add(relation)
        relation_ids.setdefault((key, mode), []).append(r["id"])
        relation_evidence.setdefault(key, []).append(dict(id=r["id"], mode=mode, relation=relation,
            reviewState=r["reviewState"], anchors=[x["anchorId"] for x in r["sourceAnchors"]]))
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
        src, dst = (clock_key(_endpoint_clock(r[k]), r) for k in ('sourceEndpoint', 'destinationEndpoint'))
        anchors = [x["anchorId"] for x in r.get("anchors", [])]
        item = dict(id=r["id"], sourceClock=src, destClock=dst,
                    transferKind=_text(r["transferKind"]) or UNKNOWN, syncMethod=_text(r["syncMethod"]) or UNKNOWN,
                    stages=r["stages"] if isinstance(r["stages"], int) and not isinstance(r["stages"], bool) else UNKNOWN,
                    relation=UNKNOWN, anchors=anchors, instancePath=list(r["instancePath"]),
                    # An instance path is not an artifact identifier or a resolved circuit view.
                    links=dict(circuit=None,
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
        pair = tuple(sorted((cell["source"], cell["dest"])))
        cell["relationEvidence"] = sorted(relation_evidence.get(pair, []), key=lambda r: (r["mode"], r["id"]))
        if pair in relations:
            cell["modeRelations"] = {mode: next(iter(values)) if len(values) == 1 else UNKNOWN
                                     for mode, values in relations[pair].items()}
        if cell["relation"] == UNKNOWN:
            cell["findingCodes"].append("relation-unknown")
    from .clock_reset_analysis_view import declared_modes
    return dict(snapshotId=snapshot_id, profileId=profile_id, status="ok", reason=None,
                declaredModes=declared_modes(snapshot_id, profile_id, accepted),
                clocks=sorted(domains), resets=resets, cells=list(cells.values()), crossings=crossings,
                unassigned=unassigned, findings=findings)
