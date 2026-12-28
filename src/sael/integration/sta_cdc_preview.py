"""Read-only preview of a registered fixed-subset STA/CDC report."""
import hashlib
import re

from sael.analysis.sta_cdc_report_candidate import _parse, MAX_BYTES


def preview(model, artifact, stream, params):
    required = {'format', 'tool', 'toolVersion', 'conditionsDigest'}
    optional = {'timeUnit', 'mode', 'corner', 'offset'}
    if (not required <= set(params) or set(params) - required - optional
            or params['format'] not in ('primetime-slack-subset', 'cdc-rule-subset')
            or any(not isinstance(params[k], str) or not 1 <= len(params[k].strip()) <= 128
                   for k in ('tool', 'toolVersion'))
            or not re.fullmatch(r'[a-f0-9]{64}', params['conditionsDigest'])
            or any(not isinstance(params[k], str) or not 1 <= len(params[k].strip()) <= 128
                   for k in ('mode', 'corner') if k in params)
            or not re.fullmatch(r'[0-9]{1,5}', params.get('offset', '0'))):
        raise ValueError('Invalid report context')
    source = model.sources.get(artifact)
    if (not source or artifact in model.stale
            or model.records[artifact].get('artifactKind') not in ('log', 'other')):
        raise ValueError('Current registered report required')
    source.check(stream)
    raw = stream.read(MAX_BYTES + 1)
    source.check(stream)
    if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != source.hash:
        raise ValueError('Report exceeds limit or digest changed')
    metadata = dict(params, sha256=source.hash, snapshotId=model.snapshot_id, profileId=model.profile)
    _, unsupported, records = _parse(raw, params['format'], metadata)
    offset = int(params.get('offset', '0'))
    if offset > len(records):
        raise ValueError('Invalid report page')
    return dict(artifactId=artifact, metadata=metadata, items=records[offset:offset + 100],
                total=len(records), nextOffset=offset + 100 if offset + 100 < len(records) else None,
                unsupportedLineCount=len(unsupported), unsupportedLines=unsupported[:100],
                status='partial' if unsupported or any(not r['complete'] for r in records)
                else 'parsed' if records else 'unknown', executionVerified=False, approval=False)
