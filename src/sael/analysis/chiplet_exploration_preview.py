"""Register scoped docs/53 §9.3 candidates in the shared exploration catalog."""
from hashlib import sha256
from types import SimpleNamespace

from .chiplet_exploration import AXES, explore
from sael.combination.interaction_cases import register_chiplet_candidates
from sael.verification.coverage_report import map_chiplet_candidates


def preview_chiplet(contract, obligations, *, snapshot, profile, obligation_links=None, exclusions=None):
    if not snapshot or not profile:
        return dict(status="unknown", reason="scope_undefined")
    if not isinstance(contract, dict) or (contract.get("snapshotId"), contract.get("profileId")) != (snapshot, profile):
        return dict(status="stale", reason="scope_mismatch")
    # Validate the contract before deriving IDs or registrations.
    initial = explore(contract, [])
    current = [o for o in obligations if isinstance(o, dict) and o.get("kind") == "VerificationObligation"
               and (o.get("snapshotId"), o.get("profileId")) == (snapshot, profile)
               and o.get("lifecycle") != "deprecated" and isinstance(o.get("id"), str)]
    known = {o["id"] for o in current}
    links = obligation_links or {}
    if not isinstance(links, dict) or set(links) - {r["key"] for r in initial["rows"]}:
        raise ValueError("obligation links refer to an unknown link/axis")
    registrations, rejected = {}, []
    for link in contract.get("links", []):
        defined = set(link.get("defined", []))
        for axis, required in AXES.items():
            key = link["id"] + "/" + axis
            if not set(required) <= defined or key in (exclusions or {}):
                continue
            refs = links.get(key, [])
            if not isinstance(refs, list) or any(not isinstance(r, str) for r in refs):
                raise ValueError("obligation links must be lists of IDs")
            valid = sorted(set(refs) & known)
            rejected.extend(dict(key=key, id=r, reason="obligation_unresolved") for r in sorted(set(refs) - known))
            seed = repr((profile, link["id"], axis)).encode("utf-8")
            cid = "CHIPLET-" + sha256(seed).hexdigest()[:20].upper()
            registrations[key] = dict(profileId=profile, snapshotId=snapshot, caseRefs=[cid], obligationRefs=valid)
    report = explore(contract, sorted(known), registrations, exclusions)
    catalog = register_chiplet_candidates(report, profile, snapshot)
    mapping = map_chiplet_candidates(SimpleNamespace(profile=profile, by_kind={"VerificationObligation": current}),
                                     catalog["registered"])
    return dict(status="candidate", exploration=report, registered=catalog["registered"], mapping=mapping,
                rejected=rejected + catalog["rejected"], behaviorVerified=False)
