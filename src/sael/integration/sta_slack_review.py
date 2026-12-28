"""Build a validated, unsaved STA candidate for explicit human review."""
import re

from sael.core.sta_slack_import import normalize


def candidate(model, body):
    if not isinstance(body, dict) or set(body) != {'snapshotId', 'profileId', 'artifactId', 'template', 'request'}:
        raise ValueError('Invalid candidate request')
    if body['snapshotId'] != model.snapshot_id or body['profileId'] != model.profile:
        raise ValueError('Snapshot or profile changed')
    artifact, template, request = body['artifactId'], body['template'], body['request']
    if (not isinstance(artifact, str) or not re.fullmatch(r'[A-Z][A-Z0-9_-]*', artifact)
            or not isinstance(template, dict) or template.get('lifecycle') != 'draft'
            or template.get('results') or template.get('edaDiagnostics') or template.get('edaMeasurements')
            or not isinstance(request, dict) or not isinstance(request.get('bindings'), list)
            or not 1 <= len(request['bindings']) <= 1000):
        raise ValueError('Provide an empty draft EvidenceRun template and 1–1000 explicit bindings')
    run, summary = normalize(model, template, artifact, request)
    summary.pop('records')
    unsupported = summary.pop('unsupportedLines')
    summary.update(unsupportedLineCount=len(unsupported), unsupportedLines=unsupported[:100],
                   bindings=request['bindings'], reviewRequest=request)
    return dict(candidate=run, summary=summary, saved=False, approval=False, executionVerified=False)
