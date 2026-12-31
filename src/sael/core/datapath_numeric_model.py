"""Candidate datapath/numeric types from docs/38 section 8.1 (candidate, not a formal schema)."""
import re
import math

UNKNOWN = 'unknown'

FIELDS = {
    'DataFormat': ('width', 'signed', 'encoding', 'fractionBits', 'scale', 'zeroPoint', 'laneCount', 'laneOrder',
                   'packing', 'floatFormat', 'specialValues', 'signedZero', 'ftz'),
    'NumericOperation': ('operandRefs', 'resultRef', 'mathDefinition', 'intermediateFormats', 'rounding',
                         'overflowPolicy', 'underflowPolicy', 'invalidValuePolicy', 'exceptionPolicy',
                         'accumulatorWidth', 'referenceModelRef'),
    'PipelineStage': ('operation', 'inputRefs', 'outputRefs', 'acceptEvent', 'produceEvent', 'outputAcceptEvent',
                      'stallRule', 'flushRule', 'resetRule', 'bubbleRule', 'transactionId', 'latency', 'latencyKind',
                      'ii', 'reductionOrder', 'roundingPoint', 'maskRule', 'tailRule'),
    'ErrorBudget': ('metric', 'limit', 'domain', 'zeroReferencePolicy'),
    'ReferenceVector': ('modelVersion', 'dependency', 'precision', 'seed', 'inputDigest'),
}
COMMON = ('id', 'type', 'snapshotId', 'profileId', 'reviewState')
ID_RE = re.compile(r'^[A-Z][A-Z0-9_-]*$')
PROFILE_RE = re.compile(r'^[A-Za-z0-9_.-]+$')
HASH_RE = re.compile(r'^[a-f0-9]{64}$')
ANCHOR_KINDS = {'md_block', 'sv_ast', 'range', 'pattern_field'}
REF_LISTS = {'operandRefs', 'intermediateFormats', 'inputRefs', 'outputRefs'}
REF_SCALARS = {'resultRef', 'referenceModelRef'}
REF_TYPES = {'operandRefs': 'DataFormat', 'intermediateFormats': 'DataFormat', 'inputRefs': 'DataFormat',
             'outputRefs': 'DataFormat', 'resultRef': 'DataFormat', 'referenceModelRef': 'ReferenceVector'}
ERROR_METRICS = {'abs', 'rel', 'ulp', 'bit_exact'}
NONNEG_INTS = {'fractionBits', 'latency', 'ii'}
POSITIVE_INTS = {'width', 'laneCount', 'accumulatorWidth'}
SPAN_KEYS = ('startLine', 'startColumn', 'endLine', 'endColumn')


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _check_field(name, value, errors):
    if value == UNKNOWN:
        return
    if name in POSITIVE_INTS and not (_is_int(value) and value >= 1):
        errors.append(f'{name}: positive integer or "unknown" required')
    elif name in NONNEG_INTS and not (_is_int(value) and value >= 0):
        errors.append(f'{name}: non-negative integer or "unknown" required')
    elif name == 'signed' and not isinstance(value, bool):
        errors.append('signed: boolean or "unknown" required')
    elif name in ('encoding', 'laneOrder') and not (isinstance(value, str) and value.strip()):
        errors.append(f'{name}: non-empty string or "unknown" required')
    elif name == 'scale' and not (_is_int(value) and value > 0 or
                                  isinstance(value, float) and math.isfinite(value) and value > 0):
        errors.append('scale: positive finite number or "unknown" required')
    elif name == 'zeroPoint' and not _is_int(value):
        errors.append('zeroPoint: integer or "unknown" required')
    elif name in REF_LISTS:
        if not isinstance(value, list) or not value or not all(isinstance(x, str) and x for x in value):
            errors.append(f'{name}: non-empty list of strings or "unknown" required')
    elif name in REF_SCALARS:
        if not (isinstance(value, str) and value):
            errors.append(f'{name}: reference string or "unknown" required')
    elif name == 'metric':
        if not (isinstance(value, str) and value in ERROR_METRICS):
            errors.append(f'metric: one of {sorted(ERROR_METRICS)} or "unknown" required')
    elif name not in POSITIVE_INTS | NONNEG_INTS | {'signed'} | REF_LISTS | REF_SCALARS | {'metric'}:
        if (isinstance(value, bool) or not isinstance(value, (str, int, float)) or value == ''
                or isinstance(value, float) and not math.isfinite(value)):
            errors.append(f'{name}: non-empty scalar or "unknown" required')


def _check_anchor(anchor, errors):
    """docs/19 Anchor fields: id, artifact, anchorKind and locator.fingerprint are all required."""
    if not (isinstance(anchor, dict) and anchor):
        errors.append('anchor: non-empty object required')
        return
    for key in ('id', 'artifact', 'anchorKind', 'locator'):
        if key not in anchor:
            errors.append(f'anchor.{key}: required')
    for key in ('id', 'artifact'):
        if key in anchor and not (isinstance(anchor[key], str) and ID_RE.match(anchor[key])):
            errors.append(f'anchor.{key}: invalid ID')
    if 'anchorKind' in anchor and (not isinstance(anchor['anchorKind'], str) or anchor['anchorKind'] not in ANCHOR_KINDS):
        errors.append(f'anchor.anchorKind: one of {sorted(ANCHOR_KINDS)} required')
    locator = anchor.get('locator')
    if 'locator' in anchor and not isinstance(locator, dict):
        errors.append('anchor.locator: object required')
    elif isinstance(locator, dict) and not (
            isinstance(locator.get('fingerprint'), str) and HASH_RE.match(locator['fingerprint'])):
        errors.append('anchor.locator.fingerprint: 64 lowercase hex required')
    if 'snapshot' not in anchor:
        errors.append('anchor.snapshot: required (contentHash and span)')
        return
    snapshot = anchor['snapshot']
    if not (isinstance(snapshot, dict) and isinstance(snapshot.get('contentHash'), str)
            and HASH_RE.match(snapshot['contentHash'])):
        errors.append('anchor.snapshot.contentHash: 64 lowercase hex required')
    if not (isinstance(snapshot, dict) and _valid_span(snapshot.get('span'))):
        errors.append('anchor.snapshot.span: startLine, startColumn, endLine, endColumn with start before end required')


def _valid_span(span):
    if not (isinstance(span, dict) and set(span) == set(SPAN_KEYS) and all(_is_int(span[k]) and span[k] >= 1
                                                                       for k in SPAN_KEYS)):
        return False
    return (span['startLine'], span['startColumn']) < (span['endLine'], span['endColumn'])


def validate_record(record, expected_snapshot=None, expected_profile=None):
    """Return a list of errors; the spec fixes no value sets, so absent facts must be "unknown", never guessed."""
    if not isinstance(record, dict):
        return ['record must be an object']
    kind = record.get('type')
    if not isinstance(kind, str) or kind not in FIELDS:
        return [f'type: one of {sorted(FIELDS)} required']
    errors = []
    allowed = set(COMMON) | set(FIELDS[kind]) | {'instance', 'anchor'}
    for name in COMMON + FIELDS[kind]:
        if name not in record:
            errors.append(f'{name}: required (use "unknown" when the spec does not state it)')
    for name in sorted(set(record) - allowed):
        errors.append(f'{name}: not part of {kind}')
    if 'id' in record and not (isinstance(record['id'], str) and ID_RE.match(record['id'])):
        errors.append('id: invalid')
    if 'profileId' in record and not (isinstance(record['profileId'], str) and PROFILE_RE.match(record['profileId'])):
        errors.append('profileId: invalid')
    if 'snapshotId' in record and not (isinstance(record['snapshotId'], str) and record['snapshotId']):
        errors.append('snapshotId: invalid')
    if expected_snapshot is not None and record.get('snapshotId') != expected_snapshot:
        errors.append('snapshotId: differs from the pinned snapshot')
    if expected_profile is not None and record.get('profileId') != expected_profile:
        errors.append('profileId: differs from the selected profile')
    if 'reviewState' in record and not (isinstance(record['reviewState'], str) and record['reviewState']):
        errors.append('reviewState: non-empty string or "unknown" required')
    if 'instance' in record and not (isinstance(record['instance'], str) and record['instance']):
        errors.append('instance: non-empty string required')
    if 'anchor' not in record:
        errors.append('anchor: required (docs/19 source anchor)')
    else:
        _check_anchor(record['anchor'], errors)
    for name in FIELDS[kind]:
        if name in record:
            _check_field(name, record[name], errors)
    if kind == 'DataFormat':
        w, f = record.get('width'), record.get('fractionBits')
        if _is_int(w) and _is_int(f) and f > w:
            errors.append('fractionBits: exceeds width')
    return errors


def unresolved_fields(record):
    """Fields still "unknown"; these must be shown as undetermined, not as confirmed values."""
    return [n for n in FIELDS.get(record.get('type'), ()) if record.get(n) == UNKNOWN]


def check_references(records):
    """Report mixed snapshot/profile sets, duplicate IDs and refs to records missing from the set."""
    def key(record):
        values = tuple(record.get(k) for k in ('snapshotId', 'profileId', 'id'))
        return values if all(isinstance(v, str) for v in values) else None

    dicts = [r for r in records if isinstance(r, dict)]
    errors = []
    scopes = set()
    for r in dicts:
        scope = (r.get('snapshotId'), r.get('profileId'))
        if all(isinstance(v, str) and v for v in scope):
            scopes.add(scope)
        else:
            errors.append(f'{r.get("id")}: missing or invalid snapshot/profile scope')
    if len(scopes) > 1:
        errors.append(f'records mix {len(scopes)} snapshot/profile scopes')
    counts = {}
    for r in dicts:
        if key(r) is not None:
            counts[key(r)] = counts.get(key(r), 0) + 1
    errors += [f'{k[2]}: duplicate id in {k[0]}/{k[1]}' for k, n in counts.items() if n > 1]
    types = {key(r): r.get('type') for r in dicts if key(r) is not None}
    for r in dicts:
        for name in REF_LISTS | REF_SCALARS:
            v = r.get(name)
            for ref in ([v] if isinstance(v, str) else v if isinstance(v, list) else []):
                if ref == UNKNOWN:
                    continue
                target = (r.get('snapshotId'), r.get('profileId'), ref)
                if not all(isinstance(x, str) for x in target) or target not in types:
                    errors.append(f'{r.get("id")}.{name}: unresolved reference {ref}')
                elif name in REF_TYPES and types[target] != REF_TYPES[name]:
                    errors.append(f'{r.get("id")}.{name}: {ref} is {types[target]}, expected {REF_TYPES[name]}')
    return errors


def admit(records, snapshot_id, profile_id):
    """Reject malformed/current-invalid records; retain foreign versions for stale display."""
    kept, rejected = [], []
    for r in records:
        if not isinstance(r, dict):
            rejected.append({'id': None, 'errors': ['record must be an object']})
            continue
        scope_known = isinstance(r.get('snapshotId'), str) and isinstance(r.get('profileId'), str)
        if not scope_known or (r.get('snapshotId'), r.get('profileId')) == (snapshot_id, profile_id):
            errors = validate_record(r, snapshot_id, profile_id)
            if errors:
                rejected.append({'id': r.get('id'), 'errors': errors})
                continue
        kept.append(r)
    return kept, rejected
