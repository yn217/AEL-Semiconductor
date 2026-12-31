"""SEC-018 candidate extraction-gap review harness (structure only, no AI calls).

Generates review obligations from a versioned policy, builds isolated inputs,
validates review results and manages a finding ledger. Policy, perspectives and
states are candidates, not an approved contract.
"""
import hashlib
import json

MODES = ('FORWARD_REVIEW', 'REVERSE_REVIEW', 'BLIND_REVIEW', 'NEGATIVE_REVIEW', 'EXCEPTION_REVIEW',
         'BOUNDARY_REVIEW', 'INTERACTION_REVIEW', 'TEMPORAL_REVIEW', 'CROSS_REFERENCE_REVIEW',
         'ADVERSARIAL_REVIEW')
PERSPECTIVES = tuple('REV-%03d' % i for i in range(1, 31))
RESULTS = ('FINDING', 'NO_FINDING', 'UNCERTAIN', 'PARTIAL', 'NOT_APPLICABLE')
KINDS = ('MISSING_EXPLICIT_REQUIREMENT', 'MISSING_CONDITION', 'MISSING_EFFECT', 'MISSING_EXCEPTION',
         'MISSING_RELATION', 'MISSING_TIMING', 'MISSING_CONSTRAINT', 'UNSUPPORTED_INFERENCE',
         'NEGATIVE_DECISION_REFUTED', 'UNDEFINED_CANDIDATE', 'CONFLICT_CANDIDATE',
         'INSUFFICIENT_CONTEXT', 'UNANALYZABLE', 'FALSE_POSITIVE_CANDIDATE')
# Findings whose cause is the source text itself, not a missed extraction.
SOURCE_UNDEFINED = ('UNDEFINED_CANDIDATE',)
# Inputs that must never reach a blind reviewer.
BLIND_FORBIDDEN = ('requirements', 'negativeDecisions', 'priorFindings')
STATES = ('OPEN', 'TRIAGED', 'FIX_PROPOSED', 'RECHECK_PENDING', 'RESOLVED',
          'REJECTED', 'DEFERRED', 'NEEDS_CONTEXT', 'STALE', 'REOPENED')
TRANSITIONS = {
    'OPEN': ('TRIAGED', 'REJECTED', 'DEFERRED', 'NEEDS_CONTEXT', 'STALE'),
    'TRIAGED': ('FIX_PROPOSED', 'REJECTED', 'DEFERRED', 'NEEDS_CONTEXT', 'STALE'),
    'FIX_PROPOSED': ('RECHECK_PENDING', 'STALE'),
    'RECHECK_PENDING': ('RESOLVED', 'REOPENED', 'STALE'),
    'RESOLVED': ('REOPENED', 'STALE'),
    'REJECTED': ('REOPENED',),
    'DEFERRED': ('TRIAGED', 'REOPENED', 'STALE'),
    'NEEDS_CONTEXT': ('TRIAGED', 'STALE'),
    'REOPENED': ('TRIAGED', 'REJECTED', 'DEFERRED', 'NEEDS_CONTEXT', 'STALE'),
    'STALE': ('REOPENED',),
}


class ReviewError(ValueError):
    pass


def digest(value):
    return 'sha256-' + hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def generate_obligations(occurrences, policy, requirements_digest):
    """Expand occurrences x policy modes x perspectives. Occurrences with no
    extracted requirement are still included. Exemptions need a reason."""
    version = policy['policyVersion']
    exempt = {}
    for item in policy.get('exemptions', ()):
        if not item.get('reason', '').strip():
            raise ReviewError('Exemption without reason')
        exempt[(item['occurrenceId'], item['mode'], item['perspectiveId'])] = item['reason']
    out = []
    for occ in occurrences:
        for mode in policy['modes']:
            if mode not in MODES:
                raise ReviewError('Unknown mode ' + mode)
            for per in policy['perspectives']:
                if per not in PERSPECTIVES:
                    raise ReviewError('Unknown perspective ' + per)
                key = (occ['occurrenceId'], mode, per)
                ident = digest([version, requirements_digest, *key])
                out.append({'reviewObligationId': 'REV-OBL-' + ident[7:19], 'mode': mode,
                            'occurrenceId': key[0], 'reviewPerspectiveId': per, 'policyVersion': version,
                            'requirementsDigest': requirements_digest,
                            'exemptReason': exempt.get(key)})
    ids = [o['reviewObligationId'] for o in out]
    if len(set(ids)) != len(ids):
        raise ReviewError('Duplicate obligation')
    return out


def build_input(obligation, source_text, requirements=(), context=(), prior=None, *, stage='BLIND'):
    """Isolated input package. Blind never carries extraction results."""
    mode = obligation['mode']
    if stage not in ('BLIND', 'COMPARE') or (stage == 'COMPARE' and mode != 'NEGATIVE_REVIEW'):
        raise ReviewError('invalid review stage')
    package = {'obligationId': obligation['reviewObligationId'], 'mode': mode,
               'source': source_text, 'context': list(context)}
    if mode == 'NEGATIVE_REVIEW':
        package['stage'] = stage
    if mode in ('FORWARD_REVIEW', 'REVERSE_REVIEW', 'ADVERSARIAL_REVIEW'):
        package['requirements'] = list(requirements)
    if mode == 'NEGATIVE_REVIEW' and stage == 'COMPARE':
        package['requirements'] = list(requirements)
    if (mode in ('FORWARD_REVIEW', 'REVERSE_REVIEW', 'ADVERSARIAL_REVIEW')
            or (mode == 'NEGATIVE_REVIEW' and stage == 'COMPARE')) and prior is not None:
        package['priorFindings'] = list(prior)
    package['inputDigest'] = digest(package)
    return package


def check_blind_isolation(package, leaked_texts=()):
    if package['mode'] != 'BLIND_REVIEW' and not (
            package['mode'] == 'NEGATIVE_REVIEW' and package.get('stage', 'BLIND') == 'BLIND'):
        return True
    if any(k in package for k in BLIND_FORBIDDEN):
        return False
    blob = json.dumps(package, ensure_ascii=False)
    return not any(t and t in blob for t in leaked_texts)


def validate_result(result, obligations_by_id, input_digests, source_evidence_ids):
    """Return list of error strings; empty means structurally accepted."""
    if not isinstance(result, dict):
        return ['invalid result object']
    errors = []
    ob = obligations_by_id.get(result.get('reviewObligationId'))
    if ob is None:
        return ['unknown obligation']
    if result.get('mode') != ob['mode'] or result.get('occurrenceId') != ob['occurrenceId']:
        errors.append('mode/occurrence mismatch')
    if result.get('reviewPerspectiveId') != ob['reviewPerspectiveId']:
        errors.append('perspective mismatch')
    expected_digest = input_digests.get(ob['reviewObligationId'])
    if not expected_digest or result.get('inputDigest') != expected_digest:
        errors.append('stale or unknown inputDigest')
    kind = result.get('result')
    if kind not in RESULTS:
        return errors + ['invalid result']
    findings = result.get('findings', [])
    if not isinstance(findings, list):
        return errors + ['invalid findings']
    if kind == 'FINDING':
        if not findings:
            errors.append('FINDING without findings')
        seen = set()
        for f in findings:
            if not isinstance(f, dict) or not isinstance(f.get('localFindingId'), str) or not f['localFindingId']:
                errors.append('invalid finding')
                continue
            if f.get('kind') not in KINDS:
                errors.append('invalid kind')
            if f.get('localFindingId') in seen:
                errors.append('duplicate localFindingId')
            seen.add(f.get('localFindingId'))
            refs = f.get('evidenceRefs')
            if f.get('kind') not in ('INSUFFICIENT_CONTEXT', 'UNANALYZABLE') and (
                    not isinstance(refs, list) or not refs or any(not isinstance(e, str) or e not in source_evidence_ids for e in refs)):
                errors.append('finding without resolvable evidence')
    elif findings:
        errors.append('findings with non-FINDING result')
    if kind == 'NO_FINDING':
        for field in ('checkedTargets', 'method', 'evidenceRefs', 'limitations'):
            if not result.get(field):
                errors.append('NO_FINDING lacks ' + field)
        refs = result.get('evidenceRefs')
        if not isinstance(refs, list) or any(not isinstance(ref, str) or ref not in source_evidence_ids for ref in refs):
            errors.append('NO_FINDING without resolvable evidence')
    if kind == 'NOT_APPLICABLE' and not str(result.get('reason', '')).strip():
        errors.append('NOT_APPLICABLE lacks reason')
    if kind in ('PARTIAL', 'UNCERTAIN') and not (
            result.get('unprocessedRanges') or result.get('unresolvedReferences') or result.get('reason')):
        errors.append(kind + ' lacks remainder')
    return errors


def tally(obligations, results, errors_by_id):
    """Obligation-level counts; each obligation counted once whatever its finding count."""
    by_id, duplicate_ids = {}, set()
    for r in results:
        key = r['reviewObligationId']
        if key in by_id:
            duplicate_ids.add(key)
        else:
            by_id[key] = r
    counts = {'expected': 0, 'exempt': 0, 'returned': 0, 'accepted': 0, 'unprocessed': 0,
              'finding': 0, 'noFinding': 0, 'unconfirmed': 0, 'findingCount': 0}
    for ob in obligations:
        if ob['exemptReason']:
            counts['exempt'] += 1
            continue
        counts['expected'] += 1
        r = by_id.get(ob['reviewObligationId'])
        if r is None:
            counts['unprocessed'] += 1
            continue
        counts['returned'] += 1
        if ob['reviewObligationId'] in duplicate_ids or errors_by_id.get(ob['reviewObligationId']):
            counts['unprocessed'] += 1
            continue
        counts['accepted'] += 1
        if r['result'] == 'FINDING':
            counts['finding'] += 1
            counts['findingCount'] += len(r['findings'])
        elif r['result'] == 'NO_FINDING':
            counts['noFinding'] += 1
        else:
            counts['unconfirmed'] += 1
    return counts


def classify_finding(finding):
    kind = finding['kind']
    if kind in SOURCE_UNDEFINED:
        return 'SOURCE_UNDEFINED'
    if kind.startswith('MISSING_') or kind == 'NEGATIVE_DECISION_REFUTED':
        return 'EXTRACTION_MISS'
    return 'REVIEW_REQUIRED'


class Ledger:
    """Append-only finding ledger; records are never deleted."""

    def __init__(self):
        self.findings = {}
        self.history = []

    def add(self, finding_id, finding, duplicate_of=None):
        if finding_id in self.findings:
            raise ReviewError('Duplicate finding id')
        self.findings[finding_id] = {'state': 'OPEN', 'finding': finding, 'duplicateOf': duplicate_of,
                                     'fixer': None, 'rechecker': None}
        self.history.append((finding_id, None, 'OPEN', 'created'))

    def move(self, finding_id, new_state, actor, reason):
        rec = self.findings[finding_id]
        if new_state not in TRANSITIONS.get(rec['state'], ()):
            raise ReviewError('Illegal transition %s -> %s' % (rec['state'], new_state))
        if not reason.strip():
            raise ReviewError('Reason required')
        if new_state == 'FIX_PROPOSED':
            rec['fixer'] = actor
        if new_state == 'RESOLVED':
            if actor == rec['fixer']:
                raise ReviewError('Fixer cannot recheck')
            rec['rechecker'] = actor
        self.history.append((finding_id, rec['state'], new_state, reason))
        rec['state'] = new_state

    def unresolved(self):
        return [i for i, r in self.findings.items() if r['state'] not in ('RESOLVED', 'REJECTED')]
