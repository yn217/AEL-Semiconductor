"""Replay and explicitly publish reviewed draft EDA candidates."""
from copy import deepcopy
from datetime import datetime, timezone
import getpass

import evidence
import model_loader as loader
from sael.integration import cdc_rule_review, sta_slack_review


def review(model, run, summary):
    if not isinstance(run, dict) or not isinstance(summary, dict) or not isinstance(summary.get('reviewRequest'), dict):
        raise ValueError('Candidate and matching provenance with reviewRequest are required')
    request = summary['reviewRequest']
    fmt = request.get('format')
    if fmt not in ('primetime-slack-subset', 'cdc-rule-subset'):
        raise ValueError('Unsupported candidate format')
    if not isinstance(run.get('extensions', {}), dict) or 'edaCandidateReview' in run.get('extensions', {}):
        raise ValueError('Candidate already contains a review record')
    template = deepcopy(run)
    field = 'edaMeasurements' if fmt == 'primetime-slack-subset' else 'edaDiagnostics'
    if not template.pop(field, None):
        raise ValueError('Candidate contains no selected evidence')
    body = dict(snapshotId=model.snapshot_id, profileId=model.profile, artifactId=summary.get('artifactId'),
                template=template, request=request)
    rebuilt = (sta_slack_review.candidate if fmt == 'primetime-slack-subset' else cdc_rule_review.candidate)(model, body)
    if loader.digest(run) != loader.digest(rebuilt['candidate']) or loader.digest(summary) != loader.digest(rebuilt['summary']):
        raise ValueError('Candidate or provenance differs from the pinned report')
    checked = evidence.import_record(model, run, True)
    digest = loader.digest(dict(candidate=run, summary=summary, snapshotId=model.snapshot_id, profileId=model.profile))
    return dict(reviewDigest=digest, runId=run['runId'], id=run['id'], state=checked['state'],
                selected=summary['selected'], format=fmt, existing=checked['existing'],
                approval=False, executionVerified=False, written=False)


def publish(model, run, summary, digest, reason):
    """Caller holds the project publication lock and has verified the latest snapshot."""
    if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 1000:
        raise ValueError('A review reason is required')
    checked = review(model, run, summary)
    if digest != checked['reviewDigest']:
        raise ValueError('Review changed; review the candidate again')
    published = deepcopy(run)
    published.setdefault('extensions', {})['edaCandidateReview'] = dict(
        reviewDigest=digest, reason=reason.strip(), reviewer=getpass.getuser(),
        reviewedAt=datetime.now(timezone.utc).isoformat(), snapshotId=model.snapshot_id,
        profileId=model.profile, provenance=summary, approval=False, executionVerified=False)
    result = evidence.import_record(model, published, False)
    return dict(checked, written=result['written'], existing=result['existing'])
