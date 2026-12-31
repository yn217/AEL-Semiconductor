"""SEC-034 human review obligations, decisions and bulk groups (pure model, no persistence)."""
import hashlib
import json
from dataclasses import dataclass, field, replace

KINDS = tuple('REV-H%03d' % n for n in range(1, 21))
DECISIONS = ('APPROVE', 'REJECT', 'REQUEST_REANALYSIS', 'REQUEST_SPEC_CHANGE', 'REQUEST_EVIDENCE',
             'MARK_AMBIGUOUS', 'MARK_CONFLICT', 'DEFER', 'ESCALATE', 'PROPOSE_NOT_APPLICABLE',
             'PROPOSE_WAIVER', 'REOPEN')
DECISION_STATE = {'APPROVE': 'APPROVED', 'REJECT': 'REJECTED', 'REQUEST_REANALYSIS': 'REANALYSIS_REQUIRED',
                  'REQUEST_SPEC_CHANGE': 'SPEC_CHANGE_REQUIRED', 'DEFER': 'DEFERRED', 'ESCALATE': 'ESCALATED'}
TERMINAL = ('APPROVED', 'REJECTED', 'REANALYSIS_REQUIRED', 'SPEC_CHANGE_REQUIRED', 'DEFERRED', 'ESCALATED')
PRIORITIES = ('P0', 'P1', 'P2', 'P3')
BULK_BLOCKED_SEVERITY = ('P0', 'P1')
BULK_BLOCKERS = ('ambiguous', 'conflict', 'missing_evidence', 'unresolved_reference')
GROUP_KEY = ('reviewKind', 'condition', 'action', 'exceptions', 'priority_rule', 'scope', 'evidenceRoles',
             'targetRevision', 'policyRevision', 'clockDomain', 'resetDomain', 'parameters')


class ReviewError(ValueError):
    pass


class VersionConflict(ReviewError):
    pass


@dataclass(frozen=True)
class Obligation:
    id: str
    target_id: str
    target_revision: str
    review_kind: str
    scope: str
    policy_revision: str
    required_roles: tuple
    required_evidence: tuple = ()
    evidence_present: tuple = ()
    dependencies: tuple = ()
    expected_decisions: int = 1
    severity: str = None
    author: str = None
    state: str = 'PENDING'
    stale: bool = False
    version: int = 0
    decisions: tuple = ()
    superseded: tuple = ()
    seen_keys: tuple = ()

    @property
    def missing_evidence(self):
        return tuple(r for r in self.required_evidence if r not in self.evidence_present)

    @property
    def priority(self):
        """Unevaluated severity is surfaced, never ranked low."""
        return self.severity if self.severity in PRIORITIES else 'UNEVALUATED'


def make_obligation(**fields):
    if fields.get('review_kind') not in KINDS:
        raise ReviewError('Unknown review kind')
    fields['required_roles'] = tuple(fields['required_roles'])
    if not fields['required_roles']:
        raise ReviewError('Required role is mandatory')
    return Obligation(**fields)


def expected_set(expected_ids, obligations):
    """Obligations come from the expected set; absent ones stay visible as ungenerated."""
    have = {o.id for o in obligations}
    return {'missing': sorted(set(expected_ids) - have), 'unexpected': sorted(have - set(expected_ids))}


def _rank(o):
    order = PRIORITIES.index(o.severity) if o.severity in PRIORITIES else -1
    return (order, -len(o.dependencies), o.id)


def queue(obligations):
    """Order only; no obligation is dropped. Reason is returned with each entry."""
    out = []
    for o in sorted(obligations, key=_rank):
        reason = 'severity %s' % o.priority
        if o.severity not in PRIORITIES:
            reason += ' (not evaluated; shown first)'
        if o.dependencies:
            reason += '; %d dependencies' % len(o.dependencies)
        out.append({'id': o.id, 'priority': o.priority, 'reason': reason, 'missingEvidence': o.missing_evidence})
    return out


def apply_decision(o, d, *, actor_roles, idempotency_key, expected_version, now=None):
    """Return (new obligation, applied). Same idempotency key replays without effect."""
    if not isinstance(idempotency_key, str) or not idempotency_key.strip():
        raise ReviewError('An idempotency key is required')
    if idempotency_key in o.seen_keys:
        previous = next((r for r in o.decisions if r.get('key') == idempotency_key), None)
        if previous is None or any(previous.get(k) != v for k, v in d.items()):
            raise VersionConflict('Idempotency key reused for a different decision')
        return o, False
    if expected_version != o.version:
        raise VersionConflict('Obligation changed; reload (have %s, got %s)' % (o.version, expected_version))
    kind = d.get('decision')
    if kind not in DECISIONS:
        raise ReviewError('Unknown decision')
    actor = d.get('actor')
    if not isinstance(actor, str) or not actor.strip() or actor != actor.strip() or actor.upper().startswith('AI'):
        raise ReviewError('A human identity is required')
    if o.stale and kind != 'REOPEN':
        raise ReviewError('Obligation is STALE; reopen or re-review')
    if o.state == 'APPROVED' and kind != 'REOPEN':
        raise ReviewError('Approved obligations must be reopened before changing the decision')
    if kind == 'REOPEN':
        if o.state not in TERMINAL and not o.stale:
            raise ReviewError('Only decided or stale obligations can be reopened')
    elif o.state == 'CANCELLED':
        raise ReviewError('Cancelled')
    if kind in ('REJECT', 'REQUEST_SPEC_CHANGE', 'MARK_CONFLICT', 'MARK_AMBIGUOUS', 'ESCALATE') and not d.get('reason'):
        raise ReviewError('Reason is required')
    if kind == 'DEFER' and not (d.get('reason') and d.get('due') and d.get('owner')):
        raise ReviewError('DEFER needs reason, due and owner')
    if kind == 'PROPOSE_WAIVER':
        if 'WAIVER_APPROVER' not in actor_roles and 'WAIVER_PROPOSER' not in actor_roles:
            raise ReviewError('Waiver needs a separate role')
        for key in ('reason', 'due', 'impact', 'gate_policy'):
            if not d.get(key):
                raise ReviewError('Waiver needs ' + key)
    if kind == 'APPROVE':
        if not set(o.required_roles) & set(actor_roles):
            raise ReviewError('Role does not permit approval')
        if o.author and o.author == actor:
            raise ReviewError('Author cannot approve own target')
        if o.missing_evidence:
            raise ReviewError('Required evidence is missing: ' + ', '.join(o.missing_evidence))
    record = dict(d, targetRevision=o.target_revision, policyRevision=o.policy_revision,
                  evidenceDigest=_digest(o.evidence_present), at=now, key=idempotency_key)
    prior = o.decisions
    if kind != 'APPROVE':
        prior = tuple(dict(x, revoked=True) if x['decision'] == 'APPROVE' else x for x in prior)
    decisions = prior + (record,)
    if kind == 'REOPEN':
        decisions = tuple(dict(x, revoked=True) if x['decision'] == 'APPROVE' else x for x in o.decisions) + (record,)
        state = 'REOPENED'
        stale = False
    elif kind == 'APPROVE':
        approvers = {x['actor'] for x in decisions if x['decision'] == 'APPROVE' and not x.get('revoked')}
        state = 'APPROVED' if len(approvers) >= o.expected_decisions else 'DECISION_PROPOSED'
        stale = o.stale
    else:
        state = DECISION_STATE.get(kind, 'DECISION_PROPOSED')
        stale = o.stale
    return replace(o, decisions=decisions, state=state, stale=stale, version=o.version + 1,
                   seen_keys=o.seen_keys + (idempotency_key,)), True


def mark_revision(o, new_revision):
    """A target change keeps old decisions immutably and marks the current one STALE."""
    if new_revision == o.target_revision:
        return o
    return replace(o, target_revision=new_revision, stale=True, state='PENDING' if o.state != 'CANCELLED' else o.state,
                   superseded=o.superseded + (o.decisions,), decisions=(), version=o.version + 1)


def close_with_commit_only(o):
    raise ReviewError('A spec fix commit alone cannot close a finding; re-extract and re-review is required')


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def group_candidates(items):
    """items: dict(obligation=Obligation, attrs=dict). Group only on exact attribute equality."""
    groups = {}
    for item in items:
        key = _digest([item['attrs'].get(k) for k in GROUP_KEY])
        groups.setdefault(key, []).append(item)
    return groups


def bulk_ineligible(o, attrs):
    reasons = []
    if o.severity not in PRIORITIES:
        reasons.append('severity not evaluated')
    elif o.severity in BULK_BLOCKED_SEVERITY:
        reasons.append('severity ' + o.severity)
    reasons.extend(k for k in BULK_BLOCKERS if attrs.get(k))
    if o.missing_evidence and 'missing_evidence' not in reasons:
        reasons.append('missing_evidence')
    if o.stale:
        reasons.append('stale')
    return reasons


@dataclass(frozen=True)
class BulkPreview:
    ids: tuple
    digest: str
    excluded: dict = field(default_factory=dict)
    differences: dict = field(default_factory=dict)


def bulk_preview(items):
    """Fix member IDs and digest. Excluded members carry reasons; members must show their differences."""
    ids, excluded, diffs, signatures, seen = [], {}, {}, {}, set()
    for item in items:
        o, attrs = item['obligation'], item['attrs']
        if o.id in seen:
            raise ReviewError('Duplicate bulk obligation')
        seen.add(o.id)
        reasons = bulk_ineligible(o, attrs)
        if any(k not in attrs for k in GROUP_KEY):
            reasons.append('incomplete classification')
        elif (attrs['reviewKind'], attrs['scope'], attrs['targetRevision'], attrs['policyRevision']) != (
                o.review_kind, o.scope, o.target_revision, o.policy_revision):
            reasons.append('classification revision mismatch')
        if reasons:
            excluded[o.id] = reasons
            continue
        ids.append(o.id)
        diffs[o.id] = attrs.get('override')
        signatures[o.id] = [o.version, o.target_revision, o.policy_revision, o.required_roles,
                            o.required_evidence, o.evidence_present, o.expected_decisions, o.author,
                            o.severity, attrs]
    ids = tuple(sorted(ids))
    by_id = {item['obligation'].id: item for item in items}
    def group_signature(item):
        o, attrs = item['obligation'], item['attrs']
        return [*[attrs[k] for k in GROUP_KEY], o.required_roles, o.required_evidence, o.expected_decisions]
    if ids and any(group_signature(by_id[i]) != group_signature(by_id[ids[0]]) for i in ids[1:]):
        raise ReviewError('Bulk obligations are not equivalent; split the group')
    return BulkPreview(ids, _digest([ids, [signatures[i] for i in ids], excluded]), excluded, diffs)


def bulk_commit(preview, items, d, *, actor_roles, idempotency_key, confirmed):
    """Re-check the digest, then record per-member evidence. All or nothing."""
    if not confirmed:
        raise ReviewError('Explicit confirmation is required')
    if not isinstance(idempotency_key, str) or not idempotency_key.strip():
        raise ReviewError('An idempotency key is required')
    current = bulk_preview(items)
    if current.digest != preview.digest or current.ids != preview.ids:
        raise ReviewError('Group changed since preview; re-preview required')
    by_id = {item['obligation'].id: item['obligation'] for item in items}
    results = {}
    for oid in preview.ids:
        o = by_id[oid]
        results[oid], _ = apply_decision(o, dict(d, bulkDigest=preview.digest), actor_roles=actor_roles,
                                         idempotency_key='%s:%s' % (idempotency_key, oid), expected_version=o.version)
    return results


def summarize(obligations, auto_verified=(), sampled=()):
    """Approval is counted per obligation; sample and AUTO_VERIFIED never become human approval."""
    total = len(obligations)
    ids = {o.id for o in obligations}
    approved_ids = {o.id for o in obligations if o.state == 'APPROVED' and not o.stale}
    auto = (set(auto_verified) & ids) - approved_ids
    return {'total': total, 'humanApproved': len(approved_ids), 'autoVerified': len(auto),
            'unreviewed': total - len(approved_ids) - len(auto), 'sampledChecked': len(set(sampled) & ids),
            'approvalRate': (len(approved_ids) / total) if total else None}
