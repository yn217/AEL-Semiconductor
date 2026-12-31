"""Snapshot-pinned read view of the address-space analysis (docs/50 9.4). CANDIDATE contract, not a formal type.

Judgement is delegated to address_space.analyze_space / check_access. Values the records do not state stay
unknown/null; no priority, alias mode, decode/error-spec anchor or owning space is inferred. An Access record
carries no space reference, so it is judged only when exactly one AddressSpace is accepted.
"""
import address_space
import model_loader

KINDS = ("AddressSpace", "Region", "Translation", "Access")


def _stated(value):
    return None if isinstance(value, dict) else value


def _space_input(space, records):
    regions = []
    for ref in space["regionRefs"]:
        region = records.get(ref)
        if not region or region["kind"] != "Region":
            return None
        regions.append(dict(id=region["id"], base=region["base"], size=region["size"],
                            priority=_stated(region["priority"]), aliasRef=region["aliasRef"],
                            translationRef=region["translationRef"], permissions=region["permissions"],
                            decodeCondition=region["decodeCondition"],
                            anchor=region["sourceAnchorRefs"][0] if region["sourceAnchorRefs"] else None))
    translations = {t["id"]: dict(id=t["id"], kind=t["translationKind"])
                    for t in records.values() if t["kind"] == "Translation"}
    return dict(unit=space["unit"], addressBits=space["addressBits"], regions=regions, translations=translations,
                errorSpec=space.get("errorSpec"))


def _unknown(snapshot_id, profile_id, reason, findings=()):
    return dict(snapshotId=snapshot_id, profileId=profile_id, status="unknown", reason=reason,
                spaces=[], findings=list(findings))


def read_view(snapshot_id, profile_id, records):
    records = [r for r in records if isinstance(r, dict) and r.get("kind") in KINDS]
    if not records:
        return _unknown(snapshot_id, profile_id, "AddressSpace/Region records are not stated")
    loaded = model_loader.load_address_space_candidates(records, snapshot_id, profile_id)
    accepted, findings = loaded["records"], loaded["findings"]
    spaces = [r for r in accepted.values() if r["kind"] == "AddressSpace"]
    if not spaces:
        return _unknown(snapshot_id, profile_id, "no AddressSpace record accepted for this snapshot/profile", findings)
    accesses = [r for r in accepted.values() if r["kind"] == "Access"]
    anchors = {r["id"]: r["sourceAnchorRefs"] for r in accepted.values() if r["kind"] == "Region"}
    out = []
    for space in spaces:
        inputs = _space_input(space, accepted)
        analysis = (address_space.analyze_space(inputs, snapshot_id, profile_id) if inputs is not None else
                    address_space._unknown_space(snapshot_id, profile_id, "one or more region references are unresolved"))
        for item in analysis["regions"]:
            item["sourceAnchorRefs"] = anchors.get(item["id"], [])
        for item in analysis["overlaps"]:
            item["sourceAnchorRefs"] = [a for rid in item["regions"] for a in anchors.get(rid, [])]
        checked = []
        for access in accesses:
            if len(spaces) != 1:
                result = dict(result="unknown", reason="Access has no space reference and several spaces exist",
                              regions=[], events=[])
            else:
                result = address_space.check_access(analysis, dict(
                    address=access["address"], lengthBytes=access["lengthBytes"], operation=access["operation"],
                    burstKind=access["burstKind"]["state"] if isinstance(access["burstKind"], dict) else access["burstKind"]))
            checked.append(dict(id=access["id"], result=result["result"], reason=result["reason"],
                                events=result["events"], regions=result["regions"],
                                snapshot=snapshot_id, profile=profile_id,
                                sourceAnchorRefs=list(dict.fromkeys(
                                    list(access["sourceAnchorRefs"]) +
                                    [a for rid in result["regions"] for a in anchors.get(rid, [])]))))
        out.append(dict(id=space["id"], status=analysis["status"], reason=analysis["reason"],
                        regions=analysis["regions"], overlaps=analysis["overlaps"], accesses=checked))
    return dict(snapshotId=snapshot_id, profileId=profile_id, status="ok", reason=None, spaces=out,
                findings=findings)
