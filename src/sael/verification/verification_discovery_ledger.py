"""docs/verification-obligation-discovery-contract.md v0.31 (candidate): target keys, durable queue,
independent-review union, denominators and completion gate. Library only; approves nothing.
Unknown denominators are None, never 0 or a guessed value."""
import json
import os

VIEWPOINTS = ('FUNC', 'BND', 'CONC', 'RES', 'BP', 'SEQ', 'FSM', 'RST', 'ARB', 'ERR', 'CFG', 'CDC', 'RDC',
              'CLK', 'PWR', 'PERF', 'END')
STATES = ('queued', 'running', 'candidate', 'needs_input', 'failed', 'blocked', 'stale')
ASSESSMENTS = ('applicable', 'not_applicable', 'undecided', 'not_assessed')
FINDINGS = ('finding', 'no_finding', 'blocked', 'not_run')
BATCH_LIMIT = 5
MAX_ATTEMPTS = 3


class LedgerError(Exception):
    pass


def target_key(requirementId, acceptanceId, profileId, viewpointId, partitionId, ruleVersion,
               caseId=None, expectationId=None):
    for name, v in (('requirementId', requirementId), ('acceptanceId', acceptanceId), ('profileId', profileId),
                    ('partitionId', partitionId), ('ruleVersion', ruleVersion)):
        if not isinstance(v, str) or not v:
            raise LedgerError(f'{name} is required')
    if viewpointId not in VIEWPOINTS:
        raise LedgerError('viewpointId is not one of the 17 IDs: ' + str(viewpointId))
    return json.dumps([requirementId, acceptanceId, profileId, viewpointId, partitionId, caseId,
                       expectationId, ruleVersion], ensure_ascii=False)


def viewpoint_assessment(state, reason=None, review_valid=False):
    """Missing state is not_assessed. Not-applicable needs a reason and a valid review, else undecided."""
    if state is None:
        return 'not_assessed'
    if state not in ASSESSMENTS:
        raise LedgerError('unknown assessment: ' + str(state))
    if state == 'not_applicable' and not (reason and review_valid):
        return 'undecided'
    return state


def split_range(low, high):
    """Boundary/representative values for an integer range; duplicates removed, no empty range invented."""
    if type(low) is not int or type(high) is not int or low > high:
        return None
    return sorted(v for v in {low, low + 1, high - 1, high} if low <= v <= high)


SOURCE_CLASSES = ('normative', 'informative', 'definition', 'assumption', 'reference', 'unclassified')


def partition_proposal(axis, partitionId, predicate, sourceAnchorRefs, representativeValues=(), boundaryValues=(),
                       assumptions=(), exclusive=None, total=None):
    """Exclusive/total must both be explicitly True to be 'confirmed'; anything unconfirmed is 'unknown'."""
    for name, v in (('axis', axis), ('partitionId', partitionId), ('predicate', predicate)):
        if not isinstance(v, str) or not v:
            raise LedgerError(f'{name} is required')
    boundary = []
    for v in boundaryValues:
        if v not in boundary:
            boundary.append(v)
    return {'axis': axis, 'partitionId': partitionId, 'predicate': predicate,
            'sourceAnchorRefs': list(sourceAnchorRefs), 'representativeValues': list(representativeValues),
            'boundaryValues': boundary, 'assumptions': list(assumptions),
            'status': 'confirmed' if exclusive is True and total is True else 'unknown'}


def source_disposition(unitId, classification, requirementRefs=(), gapCandidateRefs=(), reason=None, reviewRef=None):
    """Normative units need a requirement or a gap candidate; otherwise they stay unprocessed (not guessed).
    A reviewRef records the disposition review only, not the correctness of the requirement."""
    if not isinstance(unitId, str) or not unitId:
        raise LedgerError('unitId is required')
    if classification not in SOURCE_CLASSES:
        raise LedgerError('unknown classification: ' + str(classification))
    refs = list(dict.fromkeys(requirementRefs))
    if classification == 'normative' and not refs and not gapCandidateRefs:
        status = 'unprocessed'
    elif classification == 'unclassified':
        status = 'unprocessed'
    else:
        status = 'processed'
    return {'unitId': unitId, 'requirementRefs': refs, 'gapCandidateRefs': list(gapCandidateRefs),
            'classification': classification, 'reason': reason, 'reviewRef': reviewRef, 'status': status}


def unit_requirement_map(units, dispositions):
    """Every inventory unit maps to its disposition; units without one are listed as unprocessed."""
    units = list(units)
    if len(set(units)) != len(units):
        raise LedgerError('duplicate inventory unit')
    by = {}
    known = set(units)
    for d in dispositions:
        key = d.get('unitId')
        if key not in known or key in by:
            raise LedgerError('duplicate or out-of-scope disposition: ' + str(key))
        by[key] = d
    return {'mapped': {u: by[u] for u in units if u in by}, 'unprocessed': [u for u in units if u not in by
            or by[u]['status'] == 'unprocessed']}


def inventory_disposition_report(inventory, dispositions, *, snapshot_id, profile_id, verified_review_refs=()):
    """Report inventory processing and review independently for a bound source snapshot."""
    if not snapshot_id or not profile_id or inventory.get('snapshotId') != snapshot_id or \
            inventory.get('profileId') != profile_id:
        raise LedgerError('inventory snapshot or profile mismatch')
    units = inventory.get('units')
    if not isinstance(units, list):
        raise LedgerError('inventory units required')
    ids, blocked = [], []
    for unit in units:
        if not isinstance(unit, dict) or not isinstance(unit.get('id'), str) or not unit['id']:
            raise LedgerError('inventory unit id required')
        ids.append(unit['id'])
        if unit.get('status') == 'blocked' or unit.get('kind') == 'placeholder':
            blocked.append(unit['id'])
    mapped = unit_requirement_map(ids, dispositions)
    # A disposition cannot make an unavailable source readable.
    verified = set(verified_review_refs)
    unreviewed = [uid for uid in ids if uid not in mapped['mapped']
                  or not mapped['mapped'][uid].get('reviewRef')
                  or mapped['mapped'][uid]['reviewRef'] not in verified]
    return dict(snapshotId=snapshot_id, profileId=profile_id, total=len(ids),
                mapped=mapped['mapped'], unprocessed=mapped['unprocessed'],
                blocked=blocked, unreviewed=unreviewed,
                complete=bool(ids) and not (blocked or unreviewed or mapped['unprocessed']))


class DiscoveryQueue:
    def __init__(self, scope_digest, max_attempts=MAX_ATTEMPTS, batch_limit=BATCH_LIMIT, path=None):
        self.scope_digest, self.max_attempts, self.batch_limit = scope_digest, max_attempts, batch_limit
        self.targets, self.cursor, self.quarantine, self.partial = {}, None, [], False
        self._lease_seq = 0
        self.path = path

    def to_dict(self):
        return {'scopeDigest': self.scope_digest, 'maxAttempts': self.max_attempts, 'batchLimit': self.batch_limit,
                'targets': self.targets, 'cursor': self.cursor, 'quarantine': self.quarantine,
                'partial': self.partial, 'leaseSeq': self._lease_seq}

    def save(self):
        """Atomic write: the whole state (targets and cursor) lands together or not at all."""
        if not self.path:
            return
        tmp = self.path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(self.to_dict(), f, ensure_ascii=False)
        os.replace(tmp, self.path)

    @classmethod
    def load(cls, path):
        with open(path, encoding='utf-8') as f:
            d = json.load(f)
        q = cls(d['scopeDigest'], d['maxAttempts'], d['batchLimit'], path)
        q.targets, q.cursor, q.quarantine = d['targets'], d['cursor'], d['quarantine']
        q.partial, q._lease_seq = d['partial'], d['leaseSeq']
        return q

    def register(self, keys, cursor):
        """Targets and the enumeration cursor change together; duplicate keys are idempotent."""
        keys = list(keys)
        for k in keys:
            json.loads(k)
        for k in keys:
            self.targets.setdefault(k, {'state': 'queued', 'attempts': 0, 'leaseToken': None, 'leaseExpiry': None,
                                        'inputDigest': None, 'resultRefs': [], 'diagnostics': [], 'history': []})
        self.cursor = cursor
        self.save()

    def claim(self, now, ttl, input_digests, limit=None):
        """CAS: only queued targets (or running ones whose lease expired) are leased."""
        if ttl <= 0 or (limit is not None and (type(limit) is not int or limit < 0)):
            raise LedgerError('positive lease duration and nonnegative limit required')
        limit = self.batch_limit if limit is None else min(limit, self.batch_limit)
        picked = []
        for k, t in self.targets.items():
            if len(picked) >= limit:
                break
            if t['state'] == 'running' and t['leaseExpiry'] is not None and t['leaseExpiry'] <= now:
                self._requeue(k, 'lease expired')
            if t['state'] != 'queued':
                continue
            if k not in input_digests:
                continue
            self._lease_seq += 1
            t.update(state='running', attempts=t['attempts'] + 1, leaseToken=f'L{self._lease_seq}',
                     leaseExpiry=now + ttl, inputDigest=input_digests[k])
            picked.append((k, t['leaseToken']))
        self.save()
        return picked

    def _requeue(self, key, reason):
        t = self.targets[key]
        t['history'].append(reason)
        t['diagnostics'] = [reason]
        t.update(leaseToken=None, leaseExpiry=None)
        t['state'] = 'queued' if t['attempts'] < self.max_attempts else 'failed'

    def commit(self, key, token, input_digest, result_refs, *, now):
        """Valid lease and unchanged input only; otherwise the response is quarantined, state untouched."""
        t = self.targets.get(key)
        if t is None:
            raise LedgerError('unknown target')
        if (t['state'] != 'running' or t['leaseToken'] != token or t['inputDigest'] != input_digest
                or t['leaseExpiry'] is None or t['leaseExpiry'] <= now):
            self.quarantine.append({'key': key, 'token': token, 'inputDigest': input_digest})
            self.save()
            return False
        if not result_refs:
            self._requeue(key, 'empty response')
            self.save()
            return False
        t.update(state='candidate', resultRefs=list(result_refs), leaseToken=None, leaseExpiry=None)
        self.save()
        return True

    def release_unanswered(self, leased_keys, answered_keys):
        """Batch partially answered: unanswered running targets return to the queue."""
        for k in leased_keys:
            if k not in answered_keys and self.targets[k]['state'] == 'running':
                self._requeue(k, 'missing from batch response')
        self.save()

    def stop_for_budget(self):
        self.partial = True
        self.save()

    def resume(self, key):
        """Manual resume adds a new attempt; history is kept."""
        t = self.targets[key]
        if t['state'] not in ('failed', 'needs_input', 'blocked'):
            raise LedgerError('target is not resumable: ' + t['state'])
        t['state'] = 'queued'
        t['attempts'] = min(t['attempts'], self.max_attempts - 1)
        t['history'].append('manual resume')
        self.save()

    def mark_stale(self, scope_digest):
        """A changed scope keeps old work as stale; it is never moved into the current scope."""
        self.scope_digest = scope_digest
        for t in self.targets.values():
            t['state'], t['leaseToken'] = 'stale', None
        self.save()

    def counts(self):
        by = {s: 0 for s in STATES}
        for t in self.targets.values():
            by[t['state']] += 1
        return {'registered': len(self.targets), 'byState': by, 'unprocessed': len(self.targets) - by['candidate'],
                'partial': self.partial, 'quarantined': len(self.quarantine)}


def review_union(a, b):
    """a, b: {ruleId: finding|no_finding|blocked|not_run} from independent passes. Union keeps one-sided findings."""
    rules = sorted(set(a) | set(b))
    out = {}
    for r in rules:
        va, vb = a.get(r, 'not_run'), b.get(r, 'not_run')
        for v in (va, vb):
            if v not in FINDINGS:
                raise LedgerError('unknown review result: ' + str(v))
        if 'finding' in (va, vb):
            status = 'finding'
        elif 'blocked' in (va, vb):
            status = 'blocked'
        elif 'not_run' in (va, vb):
            status = 'not_run'
        else:
            status = 'no_finding'
        out[r] = {'status': status, 'needsHumanReview': va != vb}
    return out


def rate(numerator, denominator):
    if not isinstance(denominator, int) or isinstance(denominator, bool) or denominator <= 0:
        return None
    return numerator / denominator


def denominators(source_units, blocked_artifacts, leaf_acceptances, profiles, target_keys):
    """None inputs stay unknown. viewpoint denominator = leaf acceptances x profiles x 17."""
    vp = None if leaf_acceptances is None or profiles is None else leaf_acceptances * profiles * len(VIEWPOINTS)
    return {'source': source_units, 'sourceBlocked': blocked_artifacts, 'viewpoint': vp,
            'target': None if target_keys is None else len(target_keys)}


def completion_gate(*, queue_counts, assessments, unreviewed_targets, source_blocked, source_unclassified,
                    scope_fixed):
    """'固定scope内完了' only when nothing is unprocessed, undecided, not assessed, blocked or unreviewed."""
    reasons = []
    if not scope_fixed:
        reasons.append('scope not fixed')
    if queue_counts['registered'] == 0:
        reasons.append('no targets')
    if queue_counts.get('unprocessed') is None or queue_counts['unprocessed']:
        reasons.append('unprocessed targets')
    if queue_counts.get('partial') is not False:
        reasons.append('stopped by budget')
    if not assessments or any(a not in ('applicable', 'not_applicable') for a in assessments):
        reasons.append('undecided or not assessed viewpoints')
    if unreviewed_targets is None or unreviewed_targets:
        reasons.append('unreviewed targets')
    if source_blocked is None or source_blocked:
        reasons.append('blocked source artifacts')
    if source_unclassified is None or source_unclassified:
        reasons.append('unclassified source units')
    return {'complete': not reasons, 'label': '固定scope内完了' if not reasons else '未完了', 'reasons': reasons}


def fixed_scope_gate(*, leaf_acceptances, profiles, assessments, queue_counts, expected_targets,
                     enumeration_complete, unreviewed_targets, source_blocked, source_unclassified,
                     scope_fixed):
    """Check the actual fixed denominator before evaluating completion.

    Missing assessments and duplicate/out-of-scope rows cannot shrink the
    denominator. Unknown target totals and unfinished enumeration block completion.
    """
    pairs = set(leaf_acceptances) if leaf_acceptances is not None else None
    profile_set = set(profiles) if profiles is not None else None
    seen, states, invalid = set(), [], False
    for row in assessments or ():
        key = (row.get('requirementId'), row.get('acceptanceId'),
               row.get('profileId'), row.get('viewpointId'))
        if (key in seen or pairs is None or profile_set is None or key[:2] not in pairs
                or key[2] not in profile_set or key[3] not in VIEWPOINTS):
            invalid = True
            continue
        seen.add(key)
        states.append(viewpoint_assessment(row.get('state'), row.get('reason'),
                                            row.get('reviewValid') is True))
    expected = None if pairs is None or profile_set is None else len(pairs) * len(profile_set) * len(VIEWPOINTS)
    result = completion_gate(queue_counts=queue_counts, assessments=states,
                             unreviewed_targets=unreviewed_targets, source_blocked=source_blocked,
                             source_unclassified=source_unclassified, scope_fixed=scope_fixed)
    reasons = result['reasons']
    if invalid:
        reasons.append('duplicate or out-of-scope assessments')
    if expected is None or len(seen) != expected:
        reasons.append('assessment denominator incomplete')
    if (type(expected_targets) is not int or expected_targets <= 0 or
            queue_counts.get('registered') != expected_targets or enumeration_complete is not True):
        reasons.append('target denominator or enumeration incomplete')
    result['complete'] = not reasons
    result['label'] = '固定scope内完了' if not reasons else '未完了'
    return result


def assessment_matrix(leaf_acceptances, profiles, assessments):
    """Enumerate the fixed denominator before applying any assessment or exclusion."""
    keys = {(req, acc, profile, vp) for req, acc in leaf_acceptances
            for profile in profiles for vp in VIEWPOINTS}
    registered = {}
    for a in assessments:
        key = (a['requirementId'], a['acceptanceId'], a['profileId'], a['viewpointId'])
        if key not in keys or key in registered:
            raise LedgerError('assessment outside scope or duplicate: ' + repr(key))
        registered[key] = viewpoint_assessment(a.get('state'), a.get('reason'), a.get('reviewValid') is True)
    return [{'key': list(key), 'state': registered.get(key, 'not_assessed')} for key in sorted(keys)]


def review_matrix(target_keys, rule_ids, pass_a, pass_b, actor_a, actor_b):
    """Keep every target/rule, including unrun checks and one-sided findings."""
    if not actor_a or not actor_b or actor_a == actor_b:
        raise LedgerError('independent review identities required')
    rows = []
    for key in sorted(set(target_keys)):
        a, b = pass_a.get(key, {}), pass_b.get(key, {})
        for rule in sorted(set(rule_ids)):
            combined = review_union({rule: a.get(rule, 'not_run')}, {rule: b.get(rule, 'not_run')})[rule]
            rows.append({'targetKey': key, 'ruleId': rule, **combined})
    return rows


def coverage_axes(*, inventory_total=None, inventory_processed=None, viewpoint_total=None,
                  viewpoint_assessed=None, target_total=None, enumerated=None, generated=None,
                  processed=None, valid=None, reviewed=None, satisfied=None):
    """Unknown and zero denominators have no rate. No axis implies another."""
    return {name: {'count': count, 'total': total, 'rate': None if count is None else rate(count, total)}
            for name, count, total in (
                ('inventory', inventory_processed, inventory_total),
                ('viewpoints', viewpoint_assessed, viewpoint_total),
                ('enumerated', enumerated, target_total), ('generated', generated, None),
                ('processed', processed, target_total), ('valid', valid, None),
                ('reviewed', reviewed, target_total), ('satisfied', satisfied, None))}
