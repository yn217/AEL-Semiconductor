"""Read-only viewpoint inventory for registered leaf acceptances.

Obligation reviews are evidence of applicability for that obligation only.
This projection does not establish partition coverage or verification PASS.
"""
from collections import defaultdict

from model_loader import approved_na

VIEWPOINT_ORDER = tuple("FUNC BND CONC RES BP SEQ FSM RST ARB ERR CFG CDC RDC CLK PWR PERF END".split())


def pattern_links(model):
    """Index explicit checkpoint references only; a link does not prove coverage."""
    links = {}
    for pattern in model.by_kind.get("VerificationPattern", []):
        if model.profile not in pattern.get("profiles", []) or pattern.get("lifecycle") == "deprecated":
            continue
        refs = {}
        for checkpoint in pattern.get("expected", []):
            for oid in set(checkpoint.get("obligationRefs", [])):
                refs[oid] = refs.get(oid, 0) + 1
        for oid, count in refs.items():
            entry = links.setdefault(oid, dict(count=0, patterns=[]))
            entry["count"] += 1
            if len(entry["patterns"]) < 20:
                entry["patterns"].append(dict(id=pattern["id"], lifecycle=pattern.get("lifecycle"),
                                              checkpointCount=count))
    return links


def build(model):
    from sael.verification.pattern_detection_evidence import registered_plan_quality
    linked = pattern_links(model)
    obligations = defaultdict(list)
    for ob in model.by_kind["VerificationObligation"]:
        if (ob["profileId"] == model.profile and ob.get("lifecycle") != "deprecated"
                and ob["viewpoint"] in VIEWPOINT_ORDER and ob["viewpointVersion"] == 1):
            obligations[(ob["requirementId"], ob["acceptanceId"], ob["viewpoint"])].append(ob)
    rows = []
    counts = dict.fromkeys(("not_assessed", "candidate", "applicable", "NA", "conflict"), 0)
    requirements = sorted((r for r in model.by_kind["Requirement"]
        if r["verificationScope"] == "leaf" and r["lifecycle"] != "deprecated"
        and model.profile in r["applicability"]["profiles"]), key=lambda r: r["id"])
    requirement_sources = {r["id"]: r.get("sourceAnchorRefs", []) for r in requirements}
    keys = {(req["id"], ac["id"]) for req in requirements for ac in req["acceptance"]}
    counts["not_assessed"] = len(keys) * len(VIEWPOINT_ORDER)
    cells = {}
    for key, items in obligations.items():
        if key[:2] not in keys:
            continue
        evidence = []
        for ob in sorted(items, key=lambda o: o["id"]):
            review = model.reviews.get(ob["id"], {})
            reviewed = (review.get("decision") == "approved"
                        and ob.get("reviewId") in (None, review.get("id")))
            state = ob["applicability"]
            confirmed = reviewed and (state == "applicable" or
                (state == "NA" and bool(ob.get("reason", "").strip()) and approved_na(model, ob)))
            evidence.append(dict(id=ob["id"], applicability=state, reason=ob.get("reason", ""),
                                 condition=ob.get("condition"), lifecycle=ob.get("lifecycle"),
                                 requirementSourceAnchors=requirement_sources.get(ob["requirementId"], []),
                                 reviewed=bool(confirmed),
                                 patternLinks=linked.get(ob["id"], dict(count=0, patterns=[]))))
        states = {e["applicability"] for e in evidence if e["applicability"] != "undecided"}
        if not states:
            state = "not_assessed"
        elif len(states) > 1:
            state = "conflict"
        elif all(e["reviewed"] for e in evidence):
            state = next(iter(states))
        else:
            state = "candidate"
        counts["not_assessed"] -= 1
        counts[state] += 1
        cells[key] = dict(viewpoint=key[2], state=state, obligations=evidence)
    for req in requirements:
        for ac in req["acceptance"]:
            rows.append((req["id"], ac["id"]))
    unplanned = defaultdict(int)
    for key, cell in cells.items():
        unplanned[key[:2]] += sum(ob["applicability"] == "applicable" and not ob["patternLinks"]["count"]
                                  for ob in cell["obligations"])
    acceptance = {(req["id"], ac["id"]): {k: ac.get(k) for k in
                   ("condition", "expected", "timing", "observables", "exceptions")}
                  for req in requirements for ac in req["acceptance"]}
    return dict(viewpoints=list(VIEWPOINT_ORDER), counts=counts, total=len(rows), keys=keys,
                quality=registered_plan_quality(model),
                acceptance=acceptance,
                denominator=len(rows) * len(VIEWPOINT_ORDER), rows=rows, cells=cells,
                unplannedRows=[key for key in rows if unplanned[key]], unplannedCount=sum(unplanned.values()))


def page(plan, offset, limit, rows=None):
    """Expand the 17 columns only for the requested acceptance window."""
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 500:
        raise ValueError("invalid verification plan page")
    return [dict(requirementId=req, acceptanceId=ac, acceptance=plan["acceptance"].get((req, ac), {}), cells=[
        dict(plan["cells"].get((req, ac, vp), dict(viewpoint=vp, state="not_assessed", obligations=[])))
        for vp in VIEWPOINT_ORDER]) for req, ac in (plan["rows"] if rows is None else rows)[offset:offset + limit]]
