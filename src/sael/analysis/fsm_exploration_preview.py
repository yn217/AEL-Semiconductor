"""Version-fenced registration of FSM exploration candidates (docs/41 §9.3)."""
from types import SimpleNamespace
import fsm_contract_exploration as explorer
from sael.combination.interaction_cases import register_fsm_candidates
from sael.verification.coverage_report import map_fsm_candidates


def preview_fsm(spec, model, *, snapshot_id, profile_id, version, limit=5000, offset=0, spec_digest=None):
    if not isinstance(spec, dict) or not all(isinstance(v, str) and v
                                             for v in (snapshot_id, profile_id, version)):
        return dict(status="unknown", reason="SCOPE_UNDEFINED")
    if ((spec.get("snapshotId"), spec.get("profileId"), spec.get("version")) !=
            (snapshot_id, profile_id, version) or
            (getattr(model, "snapshot_id", None), getattr(model, "profile", None)) !=
            (snapshot_id, profile_id)):
        return dict(status="stale", reason="SCOPE_MISMATCH")
    if offset and spec_digest is None:
        return dict(status='unknown', reason='CURSOR_DIGEST_REQUIRED')
    result = explorer.explore_fsm(spec, limit, offset=offset)
    if spec_digest is not None and spec_digest != result['specDigest']:
        return dict(status='stale', reason='SPEC_DIGEST_MISMATCH')
    registration = register_fsm_candidates(result["targets"], profile_id, snapshot_id)
    current, rejected = [], []
    for obligation in model.by_kind.get("VerificationObligation", []):
        if (obligation.get("profileId") != profile_id or
            obligation.get("snapshotId", snapshot_id) != snapshot_id or
            obligation.get("specVersion", version) != version or
            obligation.get("lifecycle") == "deprecated"):
            rejected.append(obligation.get("id"))
        else:
            current.append(obligation)
    scoped = SimpleNamespace(profile=profile_id, by_kind={"VerificationObligation": current})
    mapping = map_fsm_candidates(scoped, registration["registered"])
    return dict(status="candidate", snapshotId=snapshot_id, profileId=profile_id, version=version,
                exploration=result, registration=registration, mapping=mapping,
                rejectedObligationIds=rejected, verified=False, complete=False)
