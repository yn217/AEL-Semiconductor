"""Core approval of a GapAction: exact gap version, digest and authority, then journal storage.

Authority is decided by the caller-supplied `authorize(actor_id, action)`. The
project defines no reviewer roles yet, so there is no default policy: without
an authorizer every approval is refused (fail closed) and nothing is stored.
"""
from gap_journal import GapJournal
from gap_record import gap_action_issues, gap_state
from gap_review import GapConflict
from source_completeness import anchor_basis
from model_loader import digest as record_digest


def authorize_local(root, actor, action):
    """Check local reviewer grants. Actor names are supplied by the local operator."""
    from human_review_store import policy
    try:
        config, _ = policy(root)
        roles = config["actors"].get(actor)
        rule = config["families"].get("GAP", {})
        allowed_roles = rule.get("roles", [])
        actions = rule.get("actions", [])
        allowed = (isinstance(actor, str) and not actor.upper().startswith("AI")
                   and isinstance(roles, list) and isinstance(allowed_roles, list)
                   and isinstance(actions, list) and bool(set(roles) & set(allowed_roles))
                   and action in actions)
    except (ValueError, OSError, TypeError, AttributeError):
        allowed = False
    if not allowed:
        raise PermissionError("Local GAP reviewer permission required")
    return True


def approve_registered(model, action_id, expected_digest, expected_snapshot, actor, acknowledged):
    """Apply an existing canonical action under the same policy as the CLI.

    The caller must hold the project publication lock and supply a freshly
    verified model. Recheck evidence is calculated from the current model.
    """
    from sael.source import model_loader as loader
    from sael.combination.gap_journal import GapJournal
    from sael.analysis.gap_review import GapConflict
    if model.fatal:
        raise ValueError("Invalid project cannot approve gaps")
    if model.snapshot_id != expected_snapshot:
        raise GapConflict("Snapshot changed; inspect the current gap before approval")
    action = model.records.get(action_id)
    if not action or action.get("kind") != "GapAction":
        raise ValueError("A registered GapAction is required")
    from sael.combination.gap_record import invalid_action_chains
    invalid = invalid_action_chains([r for r in model.records.values() if r.get("kind") == "GapAction"])
    if action_id in invalid:
        raise GapConflict("Gap action history is invalid or branched")
    gap = model.records.get(action["gapRef"])
    if not gap or gap.get("kind") != "GapRecord" or gap["profileId"] != model.profile:
        raise ValueError("A canonical gap in the selected profile is required")
    rechecks = {}
    if action["action"] in ("recheck", "resolve"):
        from sael.review.gap_recheck import evaluate_registered
        evaluation, present = evaluate_registered(model, gap)
        if action.get("recheckSnapshotId") != model.snapshot_id or action.get("evaluationDigest") != evaluation:
            raise GapConflict("Recheck basis changed")
        rechecks[evaluation] = (model.snapshot_id, model.profile, expected_digest, present)
    for suffix in ("", "-journal", "-wal", "-shm"):
        loader.safe_path(model.root, ".sael-workbench/canonical-gap-actions.sqlite" + suffix)
    path = loader.safe_path(model.root, ".sael-workbench/canonical-gap-actions.sqlite")
    authorize_local(model.root, actor, action["action"])
    path.parent.mkdir(exist_ok=True)
    return approve(GapJournal(path), model, gap, expected_digest, action,
                   actor_id=actor, limited_scope_acknowledged=acknowledged, registered=True,
                   authorize=lambda actor, a: authorize_local(model.root, actor, a["action"]),
                   references={ref: model.records.get(ref, {}).get("kind") for ref in action["relatedRefs"]},
                   snapshot_id=model.snapshot_id, rechecks=rechecks)


def approve(journal: GapJournal, model, record, digest, action, *, actor_id, limited_scope_acknowledged,
            authorize, references, snapshot_id, rechecks, registered=False):
    """Return (state, applied). Raises GapConflict (409), PermissionError (403) or ValueError (422).

    A refused or invalid request never touches the journal. An authorised action
    whose limited-scope acknowledgement is missing is stored as pending."""
    if not isinstance(actor_id, str) or not 1 <= len(actor_id.strip()) <= 100:
        raise ValueError("Actor required")
    if snapshot_id != model.snapshot_id:
        raise GapConflict("Review snapshot differs from the loaded model")
    issues = gap_action_issues(model, action, record, digest, registered=registered)
    if issues:
        if issues[0] in ("gap_version_mismatch", "gap_expired"):
            raise GapConflict(issues[0])
        raise ValueError(issues[0])
    if record_digest(record) != digest:
        raise GapConflict("Gap content digest changed")
    if authorize is None or authorize(actor_id, action) is not True:
        raise PermissionError("Not authorised to review this gap")
    basis = anchor_basis(model, record.get("sourceAnchorRefs") or [])
    if action["action"] == "confirm" and basis.get("approvable") is not True:
        raise ValueError("Specification basis required: " + str(basis.get("reason")))
    initial = gap_state(model, record, digest, registered=registered)
    stored = dict(action, actorId=actor_id, limitedScopeAcknowledged=bool(limited_scope_acknowledged))

    def verify(_, *, limited_scope_required):
        return not limited_scope_required or bool(limited_scope_acknowledged)

    return journal.submit(stored, verify_review=verify, references=references,
                          snapshot_id=snapshot_id, rechecks=rechecks, basis=basis, initial=initial,
                          gap_basis=record, allow_new_version=registered)
