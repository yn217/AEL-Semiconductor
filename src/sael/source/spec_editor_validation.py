"""Validate draft operations against the published source map without writing files."""
import hashlib

from sael.source import spec_editor_model as contract, spec_editor_window
from sael.source.source_index import Changed


def validate_draft(model, draft, *, profile_id):
    """Check the draft's version, profile and actual anchor bytes.

    The profile belongs to the editing context, outside the EditorDraft contract.
    Returned operations are normalized copies. No source or sidecar is published.
    """
    def result(state, diagnostics, operations=None):
        value = dict(state=state, diagnostics=diagnostics)
        if operations is not None:
            value['operations'] = operations
        return value

    def diagnostic(code, path, message):
        return dict(code=code, path=path, message=message)

    errors = contract.check_draft(draft)
    if errors:
        return result('invalid', errors)
    if not profile_id or not getattr(model, 'profile', None):
        return result('unknown', [diagnostic('profile_unknown', 'profile', 'profile is required')])
    if profile_id != model.profile:
        return result('conflict', [diagnostic('profile_mismatch', 'profile', 'profile changed')])
    artifact_id = draft['artifactId']
    source = model.sources.get(artifact_id)
    version = contract.check_base_version(draft, model.snapshot_id, source.hash if source else None)
    if version['state'] != 'match':
        return result(version['state'], [diagnostic(reason, 'draft.baseSnapshotId', reason)
                                        for reason in version['reasons']])
    if artifact_id in model.stale:
        return result('conflict', [diagnostic('source_stale', 'draft.artifactId', 'source is stale')])

    ids, seen = [], set()
    for i, op in enumerate(draft['operations']):
        ref = op['targetAnchorRef']
        record = model.records.get(ref, {})
        if record.get('kind') != 'Anchor' or record.get('artifact') != artifact_id or ref not in model.resolved:
            errors.append(diagnostic('anchor_unresolved', f'operations[{i}]', 'anchor is not resolved for this artifact'))
        elif ref not in seen:
            ids.append(ref)
            seen.add(ref)
    if errors:
        return result('invalid', errors)
    maps = {}
    try:
        for start in range(0, len(ids), spec_editor_window.MAX_ANCHORS):
            page = spec_editor_window.read_window(model, artifact_id,
                anchor_ids=ids[start:start + spec_editor_window.MAX_ANCHORS])
            maps.update((e['sourceMap']['anchorRef'], e['sourceMap']) for e in page['elements'])
        normalized = []
        with source.path.open('rb') as stream:
            source.check(stream)
            for i, op in enumerate(draft['operations']):
                path = f'operations[{i}]'
                anchor = maps.get(op['targetAnchorRef'])
                if not anchor or not anchor.get('resolved'):
                    errors.append(diagnostic('anchor_unresolved', path, 'anchor is not editable'))
                    continue
                bounds = anchor['byteSpan']
                span = op.get('range', bounds)
                if not bounds['start'] <= span['start'] <= span['end'] <= bounds['end']:
                    errors.append(diagnostic('range_outside_anchor', path + '.range', 'range is outside anchor'))
                    continue
                # Even an empty insertion range must lie on a UTF-8 boundary.
                split = False
                for position in (span['start'], span['end']):
                    stream.seek(position)
                    byte = stream.read(1)
                    split |= bool(byte and byte[0] & 0xc0 == 0x80)
                if split:
                    errors.append(diagnostic('utf8_boundary', path + '.range', 'range splits UTF-8'))
                    continue
                stream.seek(span['start'])
                raw = stream.read(span['end'] - span['start'])
                try:
                    raw.decode('utf-8')
                except UnicodeDecodeError:
                    errors.append(diagnostic('utf8_boundary', path + '.range', 'range splits UTF-8'))
                    continue
                if len(raw) != span['end'] - span['start'] or hashlib.sha256(raw).hexdigest() != op['expectedOldDigest']:
                    errors.append(diagnostic('old_digest_mismatch', path, 'original bytes differ'))
                    continue
                normalized.append(dict(op, range=dict(span)) if op['kind'] != 'sidecar_update' else dict(op))
            source.check(stream)
    except (Changed, OSError, ValueError, KeyError) as exc:
        return result('unknown', [diagnostic('source_unavailable', 'draft.artifactId', str(exc))])
    errors.extend(contract.check_overlaps(normalized))
    return result('invalid', errors) if errors else result('valid', [], normalized)
