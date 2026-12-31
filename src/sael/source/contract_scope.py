"""Resolve candidate references against a loaded, version-pinned project model."""


def project_anchor_catalog(model, snapshot, profile):
    """Return only resolved anchors whose source artifact is current in this model.

    Anchors in the common record format have no instance ownership. This catalog
    establishes source resolution and project scope, and makes no ownership claim.
    """
    if getattr(model, 'snapshot_id', None) != snapshot or getattr(model, 'profile', None) != profile:
        return None
    records = getattr(model, 'records', {})
    resolved = getattr(model, 'resolved', set())
    spans = getattr(model, 'anchor_spans', {})
    stale = getattr(model, 'stale', set())
    return {rid: dict(artifactId=record['artifact'], span=spans[rid])
            for rid in resolved if (record := records.get(rid)) and record.get('kind') == 'Anchor'
            and rid in spans and record.get('artifact') in records
            and records[record['artifact']].get('kind') == 'Artifact'
            and record['artifact'] not in stale}
