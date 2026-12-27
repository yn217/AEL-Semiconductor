"""Analyze explicitly selected §9.1 address records with the §9.2 Core rules."""
from . import address_space
from .address_scoped_catalog import address_catalog


def analyze_address_records(records, space_id, access_ids, *, snapshot, profile, instance_path,
                            anchor_ids, references, word_width=None, error_spec=None):
    """Convert candidate records without inventing decode or error policies.

    Optional word_width and error_spec carry baseSnapshotId, profileId,
    sourceAnchorRefs and respectively bytes or rules. Access association is
    supplied explicitly because Access has no space reference.
    """
    def unknown(reason, findings=()):
        return dict(status="unknown", reason=reason, findings=list(findings), approved=False)
    catalog = address_catalog(records, snapshot=snapshot, profile=profile, instance_path=instance_path,
                              anchor_ids=anchor_ids, references=references)
    blocking = [f for f in catalog["findings"] if f["code"] != "bounds-unknown"]
    if blocking or catalog["unchecked"]:
        return unknown("candidate references are unresolved", blocking)
    by_id = catalog["records"]
    space = by_id.get(space_id)
    if not space or space["kind"] != "AddressSpace":
        return unknown("address space is unresolved")
    anchors = set(anchor_ids)
    def current(item):
        return (isinstance(item, dict) and (item.get("baseSnapshotId"), item.get("profileId")) == (snapshot, profile)
                and isinstance(item.get("sourceAnchorRefs"), list) and bool(item["sourceAnchorRefs"])
                and all(isinstance(a, str) and a in anchors for a in item["sourceAnchorRefs"]))
    converted = dict(space, regions=[], translations={})
    if space["unit"] == "word" and current(word_width):
        converted["wordBytes"] = word_width.get("bytes")
    if current(error_spec) and isinstance(error_spec.get("rules"), dict):
        converted["errorSpec"] = error_spec["rules"]
    for rid in space["regionRefs"]:
        region = by_id.get(rid)
        if not region or region["kind"] != "Region":
            return unknown("region is unresolved")
        converted["regions"].append(dict(region, anchor=region["sourceAnchorRefs"][0]))
        ref = region["translationRef"]
        if ref is not None:
            tr = by_id.get(ref)
            if not tr or tr["kind"] != "Translation":
                return unknown("translation is unresolved")
            mode = tr["translationKind"]
            # A named mode alone does not establish a usable mapping.
            if (tr["sourceSpaceRef"] != space_id or mode not in address_space.TRANSLATION_MODES
                    or (mode == "remap" and not tr["mappingRef"])
                    or (mode == "offset" and not isinstance(tr["offset"], str))):
                mode = "unknown"
            converted["translations"][ref] = dict(tr, kind=mode)
    analysis = address_space.analyze_space(converted, snapshot, profile)
    for overlap in analysis["overlaps"]:
        if overlap.get("kind") == "alias" and overlap.get("aliasVerdict") != "explicit_alias":
            overlap["decodeWinner"] = "unknown"
    results = []
    for aid in access_ids:
        access = by_id.get(aid)
        if not access or access["kind"] != "Access":
            return unknown("access is unresolved")
        results.append(dict(id=aid, **address_space.check_access(analysis, access)))
    return dict(status=analysis["status"], analysis=analysis, accesses=results, approved=False)
