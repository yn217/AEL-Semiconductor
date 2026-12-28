"""Build an unsaved CDC diagnostic candidate with explicit crossing bindings."""
from copy import deepcopy
import hashlib
import re

import evidence
import model_loader as loader
from sael.analysis.sta_cdc_report_candidate import _parse, MAX_BYTES

FIELDS = ('rule', 'source', 'destination', 'sourceDomain', 'destinationDomain', 'crossing', 'waiver')
LEVELS = {'error': 'error', 'warning': 'warning', 'info': 'note', 'note': 'note', 'none': 'none'}


def candidate(model, body):
    if not isinstance(body, dict) or set(body) != {'snapshotId', 'profileId', 'artifactId', 'template', 'request'}:
        raise ValueError('Invalid CDC candidate request')
    if body['snapshotId'] != model.snapshot_id or body['profileId'] != model.profile:
        raise ValueError('Snapshot or profile changed')
    artifact, template, request = body['artifactId'], body['template'], body['request']
    keys = {'snapshotId', 'profileId', 'sha256', 'tool', 'toolVersion', 'format', 'mode', 'conditionsDigest', 'bindings'}
    if (not isinstance(artifact, str) or not re.fullmatch(r'[A-Z][A-Z0-9_-]*', artifact)
            or not isinstance(template, dict) or template.get('lifecycle') != 'draft'
            or any(template.get(k) for k in ('results', 'edaDiagnostics', 'edaMeasurements'))
            or not isinstance(request, dict) or set(request) != keys
            or request['snapshotId'] != model.snapshot_id or request['profileId'] != model.profile
            or request['format'] != 'cdc-rule-subset'
            or not isinstance(request['conditionsDigest'], str) or not re.fullmatch(r'[a-f0-9]{64}', request['conditionsDigest'])
            or not isinstance(request['mode'], str) or not 1 <= len(request['mode'].strip()) <= 128
            or not isinstance(request['bindings'], list) or not 1 <= len(request['bindings']) <= 1000):
        raise ValueError('Provide a draft template, pinned CDC context and 1–1000 explicit crossings')
    run = deepcopy(template)
    loader.validate(run)
    source = model.sources.get(artifact)
    if (run['kind'] != 'EvidenceRun' or run['profileId'] != model.profile or not source or artifact in model.stale
            or artifact not in run['artifacts'] or model.records[artifact].get('artifactKind') not in ('log', 'other')
            or request['sha256'] != source.hash
            or (request['tool'], request['toolVersion']) != (run['tool']['name'], run['tool']['version'])):
        raise ValueError('Use a current registered report and matching draft tool identity')
    with source.path.open('rb') as stream:
        source.check(stream)
        raw = stream.read(MAX_BYTES + 1)
        source.check(stream)
    if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != source.hash:
        raise ValueError('Report exceeds limit or digest changed')
    _, unsupported, records = _parse(raw, request['format'], request)
    by_line = {r['startLine']: (index, r) for index, r in enumerate(records)}
    items, mappings, seen = [], [], set()
    for binding in request['bindings']:
        if (not isinstance(binding, dict) or set(binding) != set(FIELDS) | {'startLine', 'requirementId'}
                or type(binding['startLine']) is not int or binding['startLine'] in seen
                or not isinstance(binding['requirementId'], str)):
            raise ValueError('Invalid or duplicate crossing binding')
        line = binding['startLine']
        seen.add(line)
        index, record = by_line.get(line, (None, None))
        req = model.records.get(binding['requirementId'], {})
        if (not record or not record['complete'] or any(binding[k] != record[k] for k in FIELDS)
                or record['severity'].lower() not in LEVELS or req.get('kind') != 'Requirement'
                or model.profile not in req.get('applicability', {}).get('profiles', [])):
            raise ValueError('Crossing or requirement does not match the complete report record')
        items.append(dict(id=f'CDC-TXT-L{line:06d}', category='cdc', ruleId=record['rule'],
                          level=LEVELS[record['severity'].lower()], resultKind='unknown', message=record['message'],
                          artifactId=artifact, contentHash=source.hash, reportPointer=f'/runs/0/results/{index}'))
        mappings.append(dict(requirementId=binding['requirementId'], startLine=line, endLine=record['endLine'],
                             fieldLines=record['fieldLines'], **{k: record[k] for k in FIELDS}))
    run['edaDiagnostics'] = items
    loader.validate(run)
    _, errors = evidence.validate_run(model, run, evidence.input_digests(model))
    if errors:
        raise ValueError('; '.join(message for _, message in errors))
    summary = dict(artifactId=artifact, contentHash=source.hash, format=request['format'],
                   snapshotId=model.snapshot_id, profileId=model.profile, tool=request['tool'],
                   toolVersion=request['toolVersion'], mode=request['mode'], conditionsDigest=request['conditionsDigest'],
                   selected=len(items), unselectedRecords=len(records) - len(items), mappings=mappings,
                   unsupportedLineCount=len(unsupported), unsupportedLines=unsupported[:100],
                   executionVerified=False, approval=False, reviewRequest=request)
    return dict(candidate=run, summary=summary, saved=False, approval=False, executionVerified=False)
