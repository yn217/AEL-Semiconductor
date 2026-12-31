"""Structural completeness check of AI output records (SEC-012).

Raw output is JSON Lines: one obligation record per line. Termination markers
and provider finish reasons are auxiliary and never prove completeness.
"""
import copy
import json
from ai_structured_output import parse_strict, Reject, Policy
from collections import Counter
from hashlib import sha256

CHECKER_VERSION = 'sec012-3'
SEMANTIC_KINDS = {'TRN-005', 'TRN-006', 'TRN-007', 'TRN-008', 'TRN-012'}
OPEN_SEMANTIC = {'SUSPECTED_SEMANTIC', 'UNKNOWN'}
REVIEW_TRANSITIONS = {
    'SUSPECTED_SEMANTIC': {'CONFIRMED_BY_REVIEW', 'DISMISSED', 'UNKNOWN'},
    'UNKNOWN': {'CONFIRMED_BY_REVIEW', 'DISMISSED', 'SUSPECTED_SEMANTIC'},
}
CLAUSE_KIND = {'CONDITION': 'TRN-005', 'EXCEPTION': 'TRN-005', 'ACTION': 'TRN-006', 'RELATION': 'TRN-006'}
WARNING_WORDS = (
    ('TRN-008', ('代表例', '代表的', 'representative', 'for example', 'e.g.')),
    ('TRN-007', ('その他同様', '以下同様', '省略', '要約', 'and so on', 'etc.', 'similarly', 'omitted')),
)
KEY_FIELDS = ('sourceOccurrenceId', 'perspectiveId', 'version', 'passId')
TRUNCATING_REASONS = {'length', 'max_tokens', 'max_output_tokens', 'cancel', 'canceled', 'cancelled', 'error'}
NEGATIVE_RESULTS = {'NO_REQUIREMENT', 'NOT_APPLICABLE'}


def obligation_key(record):
    return tuple(record.get(f) for f in KEY_FIELDS)


def _diag(kind, certainty, key, reason, action, **extra):
    return {'kind': kind, 'certainty': certainty, 'obligationKey': list(key) if key else None,
            'evidence': {'reason': reason, **extra}, 'action': action,
            'resolutionState': 'OPEN'}


def _valid_record(rec, scope):
    if not isinstance(rec, dict):
        return 'NOT_OBJECT'
    for f in KEY_FIELDS:
        if not isinstance(rec.get(f), str) or not rec[f]:
            return 'MISSING_' + f
    for f in ('taskId', 'attemptId'):
        if rec.get(f) != scope[f]:
            return 'SCOPE_MISMATCH_' + f
    for field in ('clauseRefs', 'coveredItems'):
        value = rec.get(field)
        if value is not None and (not isinstance(value, list) or
                                  not all(isinstance(item, str) for item in value)):
            return 'INVALID_' + field
    result = rec.get('result')
    if not isinstance(result, str):
        return 'UNKNOWN_RESULT'
    if result in NEGATIVE_RESULTS:
        if not isinstance(rec.get('reason'), str) or not rec['reason'].strip() or not rec.get('scope'):
            return 'NEGATIVE_WITHOUT_REASON'
    elif result == 'REQUIREMENTS':
        reqs = rec.get('requirements')
        if not isinstance(reqs, list) or not reqs:
            return 'EMPTY_REQUIREMENTS'
        for req in reqs:
            if not isinstance(req, (str, dict)):
                return 'INVALID_REQUIREMENT'
            if isinstance(req, dict):
                refs = req.get('clauseRefs')
                if not isinstance(req.get('text', ''), str) or (refs is not None and
                        (not isinstance(refs, list) or not all(isinstance(r, str) for r in refs))):
                    return 'INVALID_REQUIREMENT'
    elif result != 'UNCERTAIN':
        return 'UNKNOWN_RESULT'
    if result != 'UNCERTAIN' and (not isinstance(rec.get('evidence'), list) or not rec['evidence']):
        return 'MISSING_EVIDENCE'
    return None


def check_output(manifest, raw_output, finish=None):
    """finish: provider info dict, or None when it could not be obtained."""
    diagnostics, accepted, quarantined = [], {}, []
    scope = {'taskId': manifest['taskId'], 'attemptId': manifest['attemptId']}
    if not isinstance(raw_output, str):
        raise ValueError('raw output must be text')
    if len(raw_output.encode('utf-8')) > Policy().max_total_bytes:
        raise ValueError('raw output exceeds inspection limit')
    expected = set()
    for entry in manifest['expected']:
        if entry.get('supplementary') or entry.get('role') == 'supplementary':
            continue
        key = obligation_key(entry)
        if not all(isinstance(v, str) and v.strip() for v in key) or key in expected:
            raise ValueError('invalid or duplicate expected obligation')
        expected.add(key)
    if finish is not None and not isinstance(finish, dict):
        raise ValueError('finish must be an object or null')
    raw_reason = (finish or {}).get('finishReason')
    # Providers differ in capitalization and separators. Unknown values stay
    # UNKNOWN; never infer a successful finish from an arbitrary value.
    reason = raw_reason.strip().lower().replace('-', '_') if isinstance(raw_reason, str) else raw_reason
    if reason is None:
        termination = 'UNKNOWN'
        diagnostics.append(_diag('TRN-001', 'UNKNOWN', None, 'FINISH_REASON_UNAVAILABLE', 'NONE'))
    elif isinstance(reason, str) and reason in TRUNCATING_REASONS:
        termination = 'TRUNCATED'
        diagnostics.append(_diag('TRN-001', 'CONFIRMED_STRUCTURAL', None, 'FINISH_' + reason.upper(),
                                 'REQUEUE', finishReason=raw_reason))
    elif isinstance(reason, str) and reason in {'stop', 'end_turn', 'completed'}:
        termination = 'NORMAL'
    else:
        termination = 'UNKNOWN'
        diagnostics.append(_diag('TRN-001', 'UNKNOWN', None, 'FINISH_REASON_UNRECOGNIZED', 'NONE'))

    text = raw_output
    lines = text.split('\n')
    records, observed_keys, returned_count = [], Counter(), 0
    for no, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            rec = parse_strict(line, Policy())
        except (ValueError, Reject):
            quarantined.append({'line': no, 'reason': 'SYNTAX'})
            diagnostics.append(_diag('TRN-002', 'CONFIRMED_STRUCTURAL', None, 'BROKEN_RECORD',
                                     'REQUEUE', line=no))
            continue
        # A parseable tail can still be a truncated stream. Only newline-framed
        # records have a confirmed boundary, even if the provider reports stop.
        if no == len(lines):
            quarantined.append({'line': no, 'reason': 'UNTERMINATED_RECORD'})
            diagnostics.append(_diag('TRN-002', 'CONFIRMED_STRUCTURAL', None, 'UNTERMINATED_RECORD',
                                     'REQUEUE', line=no))
            continue
        returned_count += 1
        candidate = obligation_key(rec)
        if all(isinstance(v, str) and v for v in candidate):
            observed_keys[candidate] += 1
        problem = _valid_record(rec, scope)
        if not problem and manifest.get('inputDigest') and rec.get('inputDigest') != manifest['inputDigest']:
            problem = 'INPUT_DIGEST_MISMATCH'
        if not problem and rec.get('result') != 'UNCERTAIN' and manifest.get('sourceDigests') is not None:
            expected_digest = manifest['sourceDigests'].get(rec['sourceOccurrenceId'])
            if expected_digest is None or not any(isinstance(e, dict) and
                    e.get('occurrenceId') == rec['sourceOccurrenceId'] and e.get('digest') == expected_digest
                    for e in (rec.get('evidence') if isinstance(rec.get('evidence'), list) else [])):
                problem = 'SOURCE_EVIDENCE_MISMATCH'
        if not problem and rec.get('result') in NEGATIVE_RESULTS and manifest.get('sourceDigests') is not None:
            checked = rec.get('scope')
            if isinstance(checked, dict):
                checked = checked.get('occurrenceId') or checked.get('sourceOccurrenceId')
            if isinstance(checked, list):
                checked = checked[0] if len(checked) == 1 else None
            if checked != rec['sourceOccurrenceId']:
                problem = 'NEGATIVE_SCOPE_MISMATCH'
        if problem:
            quarantined.append({'line': no, 'reason': problem})
            kind = {'NEGATIVE_WITHOUT_REASON': 'TRN-010', 'NEGATIVE_SCOPE_MISMATCH': 'TRN-010',
                    'MISSING_EVIDENCE': 'TRN-009',
                    'SOURCE_EVIDENCE_MISMATCH': 'TRN-009', 'INPUT_DIGEST_MISMATCH': 'TRN-004'}.get(problem, 'TRN-002')
            key = obligation_key(rec) if isinstance(rec, dict) else None
            diagnostics.append(_diag(kind, 'CONFIRMED_STRUCTURAL', key, problem, 'REQUEUE', line=no))
            continue
        records.append(rec)

    counts = Counter(obligation_key(r) for r in records)
    conflicted = set()
    for key, n in observed_keys.items():
        if n > 1:
            conflicted.add(key)
            diagnostics.append(_diag('TRN-003', 'CONFIRMED_STRUCTURAL', key, 'DUPLICATE_RECORD',
                                     'REVIEW', multiplicity=n))
    unexpected = set()
    for rec in records:
        key = obligation_key(rec)
        if key not in expected:
            if key not in unexpected:
                diagnostics.append(_diag('TRN-003', 'CONFIRMED_STRUCTURAL', key, 'UNEXPECTED_KEY', 'DISCARD'))
            unexpected.add(key)
        elif key not in conflicted:
            accepted[key] = rec

    missing = expected - set(counts)
    for key in sorted(missing):
        diagnostics.append(_diag('TRN-004', 'CONFIRMED_STRUCTURAL', key, 'MISSING_RECORD', 'REQUEUE'))
    remaining = expected - set(accepted)
    if (finish or {}).get('completionMarker') and remaining:
        diagnostics.append(_diag('TRN-011', 'CONFIRMED_STRUCTURAL', None, 'MARKER_WITH_REMAINING',
                                 'REVIEW', remaining=len(remaining)))
    entries = {tuple(e.get(f) for f in KEY_FIELDS): e for e in manifest['expected']
               if not e.get('supplementary') and e.get('role') != 'supplementary'}
    diagnostics += semantic_candidates(entries, accepted)
    input_digest = sha256(text.encode('utf-8')).hexdigest()
    for i, d in enumerate(diagnostics, 1):
        key = d['obligationKey']
        d.update(diagnosticId='DIAG-%03d' % i, checkerVersion=CHECKER_VERSION, inputResultDigest=input_digest,
                 expectedObligationRef=key_id(key) if key else None,
                 sourceOccurrenceId=key[0] if key else None, perspectiveId=key[1] if key else None, **scope)
    accepted_digest = sha256(json.dumps([[list(k), accepted[k]] for k in sorted(accepted)],
                                        sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
    result = {
        'checkerVersion': CHECKER_VERSION, 'termination': termination,
        'expectedCount': len(expected), 'returnedRecordCount': returned_count,
        'acceptedKeys': sorted(accepted), 'missingKeys': sorted(missing),
        'unexpectedKeys': sorted(unexpected), 'conflictedKeys': sorted(conflicted),
        'structuralRemainingKeys': sorted(remaining), 'quarantined': quarantined,
        'structuralComplete': not remaining and not quarantined and not unexpected and termination == 'NORMAL',
        'acceptedDigest': accepted_digest, 'inputResultDigest': input_digest,
        'acceptedRecords': {key_id(k): accepted[k] for k in accepted},
        'diagnostics': diagnostics,
    }
    return summarize(result)


def key_id(key):
    return json.dumps(list(key), ensure_ascii=False)


def summarize(result):
    """Derive remaining/review obligations and counts from diagnostics; diagnostics count != missing obligations."""
    diags = result['diagnostics']
    confirmed = {tuple(d['obligationKey']) for d in diags
                 if d['kind'] in SEMANTIC_KINDS and d['certainty'] == 'CONFIRMED_BY_REVIEW'}
    review = {tuple(d['obligationKey']) for d in diags
              if d['kind'] in SEMANTIC_KINDS and d['certainty'] in OPEN_SEMANTIC and d['resolutionState'] == 'OPEN'}
    uncertain = {obligation_key(r) for r in result.get('acceptedRecords', {}).values()
                 if r.get('result') == 'UNCERTAIN'}
    review |= uncertain
    remaining = set(map(tuple, result['structuralRemainingKeys'])) | confirmed
    result['uncertainKeys'] = sorted(uncertain)
    result['remainingKeys'] = sorted(remaining)
    result['reviewKeys'] = sorted(review)
    result['counts'] = {'diagnostics': len(diags), 'remainingObligations': len(remaining),
                        'reviewObligations': len(review)}
    result['complete'] = result['structuralComplete'] and not remaining and not review
    return result


def semantic_candidates(entries, accepted):
    """Semantic omission candidates for structurally valid records. Never CONFIRMED_STRUCTURAL.

    Clause lists in the manifest are an (possibly incomplete) decomposition of the source text; without them the
    denominator is provisional and no clause check is made."""
    out = []
    for key in sorted(accepted):
        rec, entry = accepted[key], entries.get(key, {})
        if rec.get('result') == 'UNCERTAIN':
            out.append(_diag('TRN-012', 'UNKNOWN', key, 'SEMANTIC_RESULT_UNRESOLVED', 'REVIEW'))
            continue
        clauses = entry.get('clauses')
        refs = rec.get('clauseRefs')
        flagged = set()
        if entry.get('denominatorProvisional') and not clauses:
            out.append(_diag('TRN-012', 'UNKNOWN', key, 'SOURCE_CLAUSES_NOT_VERIFIED', 'REVIEW'))
        if clauses:
            if not isinstance(refs, list):
                out.append(_diag('TRN-012', 'UNKNOWN', key, 'CLAUSE_MAPPING_ABSENT', 'REVIEW'))
            else:
                for c in clauses:
                    if c['id'] in refs:
                        continue
                    flagged.add(c['id'])
                    kind = CLAUSE_KIND.get(c.get('type'), 'TRN-012')
                    cert = 'UNKNOWN' if c.get('unresolvedRef') else 'SUSPECTED_SEMANTIC'
                    out.append(_diag(kind, cert, key, 'CLAUSE_NOT_COVERED', 'REANALYZE', clauseId=c['id'],
                                     clauseType=c.get('type'), text=c.get('text'),
                                     unresolvedRef=bool(c.get('unresolvedRef'))))
        reqs = rec.get('requirements') or []
        for req in reqs:
            if isinstance(req, dict) and len(req.get('clauseRefs') or []) > 1:
                out.append(_diag('TRN-007', 'SUSPECTED_SEMANTIC', key, 'MULTIPLE_CLAUSES_IN_ONE_REQUIREMENT',
                                 'REANALYZE', clauseRefs=list(req['clauseRefs'])))
        hits = set()
        for req in reqs:
            text = req.get('text', '') if isinstance(req, dict) else str(req)
            for kind, words in WARNING_WORDS:
                for w in words:
                    if w in text.lower() and (kind, w) not in hits:
                        hits.add((kind, w))
                        out.append(_diag(kind, 'SUSPECTED_SEMANTIC', key, 'WARNING_WORD', 'REVIEW', word=w,
                                         standalone=True))
        items = entry.get('enumeratedItems')
        if items:
            covered = set(rec.get('coveredItems') or [])
            absent = [i for i in items if i not in covered]
            if absent:
                out.append(_diag('TRN-008', 'SUSPECTED_SEMANTIC', key, 'ENUMERATED_ITEMS_NOT_COVERED', 'REANALYZE',
                                 missingItemCount=len(absent), enumeratedCount=len(items), sample=absent[:10]))
        ind = entry.get('independent')
        if ind and isinstance(refs, list):
            diff = [c for c in ind.get('clauseIds', []) if c not in refs and c not in flagged]
            if diff:
                out.append(_diag('TRN-012', 'SUSPECTED_SEMANTIC', key, 'INDEPENDENT_EXTRACTION_DIFF', 'REVIEW',
                                 independentPassId=ind.get('passId'), onlyInIndependent=diff))
    return out


def resolve_diagnostic(result, diagnostic_id, certainty, actor, note, at=None):
    """Move a semantic diagnostic through review. Structural findings cannot be dismissed. Returns a new result."""
    if not actor:
        raise ValueError('actor required')
    new = copy.deepcopy(result)
    for d in new['diagnostics']:
        if d['diagnosticId'] != diagnostic_id:
            continue
        if d['kind'] not in SEMANTIC_KINDS or d['certainty'] not in REVIEW_TRANSITIONS:
            raise ValueError('diagnostic %s cannot be resolved (%s/%s)' % (diagnostic_id, d['kind'], d['certainty']))
        if certainty not in REVIEW_TRANSITIONS[d['certainty']]:
            raise ValueError('illegal certainty change %s -> %s' % (d['certainty'], certainty))
        d.setdefault('resolutionHistory', []).append(
            {'from': d['certainty'], 'to': certainty, 'actor': actor, 'note': note, 'at': at})
        d['certainty'] = certainty
        d['resolutionState'] = 'OPEN' if certainty in OPEN_SEMANTIC else 'RESOLVED'
        return summarize(new)
    raise ValueError('unknown diagnostic ' + diagnostic_id)


REQUEUE_POLICY_FIELDS = ('maxRetries', 'minSplitUnit', 'chunkSize', 'humanConfirmAfter')


def requeue_policy(**policy):
    """No defaults: limits are caller decisions pending approval (SEC-012 s10)."""
    missing = [f for f in REQUEUE_POLICY_FIELDS if not isinstance(policy.get(f), int) or policy[f] < 1]
    if missing:
        raise ValueError('requeue policy needs positive integers: ' + ', '.join(missing))
    if policy['chunkSize'] < policy['minSplitUnit']:
        raise ValueError('chunkSize is below the minimum split unit')
    policy.setdefault('trnToReason', {})
    return policy


def plan_requeue_set(result, policy, scope, revision, attempts=None):
    """Requeue set == remaining obligations (never shrunk). Semantic candidates go to independent re-analysis."""
    from requeue_scheduler import plan_requeue
    policy = requeue_policy(**policy)
    attempts = attempts or {}
    remaining = [key_id(k) for k in result['remainingKeys']]
    by_key = {}
    for d in result['diagnostics']:
        if d['obligationKey'] and d['kind'] in policy['trnToReason']:
            by_key.setdefault(key_id(d['obligationKey']), []).append(policy['trnToReason'][d['kind']])
    plans = plan_requeue(scope, revision, remaining, reasons=by_key, chunk_size=policy['chunkSize'])['plans']
    human = set()
    for p in plans:
        worst = max(attempts.get(o, 0) for o in p['primary'])
        if worst >= policy['maxRetries']:
            p['state'], p['diagnostic'] = 'BLOCKED', 'RETRY_LIMIT'
            human.update(p['primary'])
        elif worst >= policy['humanConfirmAfter']:
            p['approvalRequired'] = True
            human.update(p['primary'])
    requeue = sorted(o for p in plans for o in p['primary'])
    if requeue != sorted(remaining):
        raise ValueError('requeue set differs from remaining obligations')
    return {'requeueKeys': requeue, 'plans': plans, 'humanConfirmKeys': sorted(human),
            'reanalysisKeys': [key_id(k) for k in result['reviewKeys']], 'policy': policy}


def finish_from_model_result(model_result):
    """Map providers.ModelResult to the finish dict; absent values stay None, never invented."""
    return {'finishReason': getattr(model_result, 'finishReason', None),
            'usage': getattr(model_result, 'usage', None)}


def safe_check_output(manifest, raw_output, finish=None):
    try:
        return check_output(manifest, raw_output, finish)
    except Exception as exc:
        return {'checkerVersion': CHECKER_VERSION, 'termination': 'UNKNOWN', 'complete': False,
                'status': 'BLOCKED', 'error': type(exc).__name__, 'diagnostics': []}
