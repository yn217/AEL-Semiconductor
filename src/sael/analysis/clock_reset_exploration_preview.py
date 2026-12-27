"""Scoped read-only §8.3 registration using the existing clock/reset explorer."""
from . import clock_reset_exploration as explorer
from types import SimpleNamespace
from sael.combination.interaction_cases import register_clock_reset_candidates
from sael.verification.coverage_report import map_clock_reset_candidates


def preview_clock_reset(spec, model, *, snapshot_id, profile_id, version):
    """Keep candidate, exclusion, unknown and obligation evidence separate."""
    if not snapshot_id or not profile_id or not version or not isinstance(spec, dict):
        return dict(status="unknown", reason="SCOPE_UNDEFINED")
    if ((spec.get("snapshotId"), spec.get("profileId"), spec.get("version"))
            != (snapshot_id, profile_id, version)
            or getattr(model, "snapshot_id", None) != snapshot_id
            or getattr(model, "profile", None) != profile_id):
        return dict(status="stale", reason="SCOPE_MISMATCH")
    result = explorer.explore(profile_id, version, modes=spec.get("modes"),
                              out_of_scope=spec.get("outOfScope"), pulse_limits=spec.get("pulseLimits"))
    obligations, current, rejected = [], [], []
    for ob in model.by_kind.get("VerificationObligation", []):
        if (ob.get("profileId") != profile_id or ob.get("snapshotId", snapshot_id) != snapshot_id
                or ob.get("specVersion", version) != version or ob.get("lifecycle") == "deprecated"):
            rejected.append(ob.get("id"))
        else:
            current.append(ob)
            if ob.get("candidateRefs"):
                obligations.append(ob)
    registration = register_clock_reset_candidates(result, obligations, profile_id, version)
    scoped_model = SimpleNamespace(profile=profile_id, by_kind={"VerificationObligation": current})
    mapping = map_clock_reset_candidates(scoped_model, registration["registered"])
    return dict(status="candidate", snapshotId=snapshot_id, profileId=profile_id, specVersion=version,
                candidates=result["candidates"], registration=registration, mapping=mapping,
                rejectedObligationIds=rejected, mtbf=explorer.mtbf(spec.get("mtbf")),
                behaviorVerified=False, complete=False)
