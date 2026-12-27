"""Candidate §7.1 review of interface data using the existing schema validator."""


def review_interface_bundle(records, *, profile_id, snapshot_id, instance_ids=None,
                            anchor_ids=None, external_ids=None):
    """Keep schema validity, reference resolution and review authority separate."""
    from sael.source.model_loader import check_interface_contracts

    if not isinstance(records, list) or not records or not profile_id or not snapshot_id:
        return dict(status='unknown', diagnostics=['Bundle and scope are required'], approved=False)
    problems = [message for _, message in check_interface_contracts(records, instance_ids, anchor_ids, external_ids)]
    for record in records:
        if isinstance(record, dict) and (record.get('profileId'), record.get('baseSnapshotId')) != (profile_id, snapshot_id):
            problems.append('Record scope differs from requested profile or snapshot')
    unchecked = [name for name, registry in (('instances', instance_ids), ('anchors', anchor_ids),
                                              ('externalReferences', external_ids)) if registry is None]
    return dict(status='unknown' if problems or unchecked else 'validated', diagnostics=problems,
                unchecked=unchecked, approved=False, executionEvidence=False)
