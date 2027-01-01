"""Connect manual gap review to the local journal without changing source files."""
from dataclasses import asdict, replace
from contextlib import closing
from hashlib import sha256
import json
import re
import sqlite3

from gap_journal import GapJournal
from gap_review import GapConflict, GapState, current_view
from interaction_preview import gap_candidates, load_gap_interaction as load_interaction, interaction_findings, _spec_anchors
from interaction_cases import interaction_diagnostics, sequence_diagnostics
from model_loader import safe_path
import gap_drafts
from sael.analysis.gap_questions_candidate import question_for_manual_gap
from source_completeness import anchor_basis


def _journal(root):
    for suffix in ('', '-journal', '-wal', '-shm'):
        safe_path(root, '.sael-workbench/gap-actions.sqlite' + suffix)
    return GapJournal(safe_path(root, '.sael-workbench/gap-actions.sqlite'))


def _digest(gap):
    return sha256(json.dumps(gap, sort_keys=True, ensure_ascii=False,
                             separators=(',', ':')).encode()).hexdigest()


def _source_anchor(model, key):
    if key not in model.resolved or key not in model.anchor_spans:
        return None
    record = model.records.get(key, {})
    artifact = record.get('artifact')
    source = getattr(model, 'sources', {}).get(artifact)
    return dict(artifact=artifact, span=model.anchor_spans[key], hash=getattr(source, 'hash', None))


def _related_evidence(model, anchors):
    from sael.combination.combination_preview import related_links, related_patterns, related_execution_evidence
    return dict(relatedLinks=related_links(model, anchors), relatedPatterns=related_patterns(model, anchors),
                relatedEvidence=related_execution_evidence(model, anchors))


def _candidate(model, gap_id):
    if not re.fullmatch(r'GAP-[A-F0-9]{16}', gap_id):
        raise ValueError('Invalid gap ID')
    gap = next((g for g in gap_candidates(model) if g['id'] == gap_id), None)
    if gap is None:
        raise KeyError(gap_id)
    digest = _digest(gap)
    missing = (gap['code'],) if gap['code'] in ('missing_basis', 'unresolved_basis', 'no_expectation') else ()
    state = GapState(gap_id, 1, digest, model.profile, tuple(gap['caseRefs']),
                     tuple(gap['expectationRefs'] or gap['caseRefs']), missing)
    return gap, state


def review_states(model, gaps):
    """Return current review states, marking superseded decisions stale."""
    journal = _journal(model.root)
    if not journal.path.exists():
        return {}
    with closing(sqlite3.connect(journal.path.as_uri() + '?mode=ro', uri=True)) as db:
        rows = dict(db.execute('SELECT gap_id,state FROM gap_state'))
        try:
            latest = dict(db.execute('SELECT gap_id,payload FROM gap_log '
                                     'WHERE seq IN (SELECT MAX(seq) FROM gap_log GROUP BY gap_id)'))
        except sqlite3.OperationalError:
            latest = {}
    by_id = {gap['id']: gap for gap in gaps}
    states = {}
    evaluator = None
    for gap_id, raw in rows.items():
        state = json.loads(raw)
        gap = by_id.get(gap_id)
        if state['profile'] != model.profile or gap is None:
            continue
        review = state['review']
        if gap.get('archived'):
            if evaluator is None:
                evaluator = GapEvaluation(model)
            try:
                digest, present = evaluator.evaluate({k: v for k, v in gap.items() if k != 'archived'})
                if state['disposition'] == 'resolved' and (present or state['recheck_snapshot'] != model.snapshot_id
                                                           or state['recheck_digest'] != digest):
                    review = 'stale'
            except GapConflict:
                review = 'stale'
        elif state['digest'] != _digest(gap):
            review = 'stale'
        actor = json.loads(latest[gap_id]).get('actorId') if gap_id in latest else None
        states[gap_id] = dict(review=review, assignee=actor)
    return states


def review_counts(model, gaps):
    journal = _journal(model.root)
    counts = dict(confirmed=0, resolved=0, acceptedRisk=0)
    if not journal.path.exists():
        return counts
    with closing(sqlite3.connect(journal.path.as_uri() + '?mode=ro', uri=True)) as db:
        rows = dict(db.execute('SELECT gap_id,state FROM gap_state'))
    evaluator = None
    for gap in gaps:
        if gap['id'] not in rows:
            continue
        state = json.loads(rows[gap['id']])
        if state['profile'] != model.profile:
            continue
        if gap.get('archived'):
            current_resolution = False
            if evaluator is None:
                evaluator = GapEvaluation(model)
            basis = {k: v for k, v in gap.items() if k != 'archived'}
            try:
                digest, present = evaluator.evaluate(basis)
            except GapConflict:
                continue
            if state['disposition'] == 'resolved':
                current_resolution = (not present and state['recheck_snapshot'] == model.snapshot_id
                                      and state['recheck_digest'] == digest)
        else:
            if state['digest'] != _digest(gap):
                continue
            # A current diagnostic is still present. A stored resolution must
            # never count as resolved while that diagnostic is in this list.
            current_resolution = False
        counts['confirmed'] += state['review'] == 'confirmed'
        counts['resolved'] += current_resolution and state['review'] == 'confirmed' and state['disposition'] == 'resolved'
        counts['acceptedRisk'] += (not gap.get('archived') and state['review'] == 'confirmed'
                                   and state['disposition'] == 'accepted_risk')
    return counts


def available_actions(state):
    pair = state.review, state.disposition
    if state.review == 'stale':
        return ['reassess']
    if pair == ('candidate', 'open'):
        return ['confirm', 'reject', 'request_input']
    if pair == ('candidate', 'needs_input'):
        return ['confirm', 'reject']
    if pair == ('rejected', 'open') or pair in (('confirmed', 'resolved'), ('confirmed', 'accepted_risk')):
        return ['reopen']
    if state.review == 'confirmed' and state.disposition in ('open', 'needs_input', 'draft_ready', 'awaiting_change', 'recheck'):
        actions = ['accept_risk']
        if state.disposition == 'open':
            actions.append('request_input')
        if state.disposition in ('open', 'needs_input'):
            actions.append('draft_ready')
        if state.disposition in ('open', 'draft_ready'):
            actions.append('awaiting_change')
        return actions
    return []


def archived_gaps(model, current):
    """Expose previously reviewed gaps that disappeared from the current diagnostics."""
    journal = _journal(model.root)
    if not journal.path.exists():
        return []
    known = {g['id'] for g in current}
    result = []
    with closing(sqlite3.connect(journal.path.as_uri() + '?mode=ro', uri=True)) as db:
        try:
            rows = db.execute('''SELECT s.gap_id,s.state,b.revision,b.payload FROM gap_state s
                JOIN gap_basis b ON b.gap_id=s.gap_id AND b.revision=(
                    SELECT MAX(x.revision) FROM gap_basis x WHERE x.gap_id=s.gap_id)''')
            for gap_id, raw, revision, payload in rows:
                if gap_id in known:
                    continue
                state = json.loads(raw)
                if (state['profile'] == model.profile and state['review'] == 'confirmed'
                        and state['revision'] == revision):
                    result.append(dict(json.loads(payload), archived=True))
        except sqlite3.OperationalError as error:
            if 'no such table: gap_basis' not in str(error):
                raise
    return result


class GapEvaluation:
    """Share one preview read and one diagnostic calculation per case in a request."""
    def __init__(self, model):
        self.model = model
        _, self.cases, _, self.preview_digest = load_interaction(model)
        self.diagnostics = {}

    def case(self, case_id):
        if case_id not in self.cases:
            raise GapConflict('Original case is unavailable')
        if case_id not in self.diagnostics:
            case = self.cases[case_id]
            expectations = case['expectations']
            if case.get('kind') == 'InteractionCase':
                findings = interaction_findings(self.model, case)
            else:
                anchors = _spec_anchors(self.model, case)
                findings = interaction_diagnostics(expectations, anchors)
                if expectations and 'steps' in case:
                    findings.extend(sequence_diagnostics(case['steps'], expectations))
            if not expectations:
                findings.append(dict(code='no_expectation', expectationIds=[]))
            by_code, by_endpoint = {}, {}
            for index, finding in enumerate(findings):
                by_code.setdefault(finding['code'], []).append(index)
                for endpoint in finding['expectationIds']:
                    by_endpoint.setdefault((finding['code'], endpoint), []).append(index)
            self.diagnostics[case_id] = {e['id'] for e in expectations}, findings, by_code, by_endpoint
        return self.diagnostics[case_id]

    def evaluate(self, gap):
        findings = []
        wanted = set(gap['expectationRefs'])
        for case_id in gap['caseRefs']:
            ids, diagnostics, by_code, by_endpoint = self.case(case_id)
            if gap['code'] == 'discontinuous_literals' and 'steps' not in self.cases[case_id]:
                raise GapConflict('Original timing steps are unavailable')
            if not wanted <= ids:
                raise GapConflict('Original expectations are unavailable')
            indexes = (sorted({i for endpoint in wanted for i in by_endpoint.get((gap['code'], endpoint), ())})
                       if wanted else by_code.get(gap['code'], ()))
            findings.extend(diagnostics[i] for i in indexes)
        digest = sha256(json.dumps([self.model.snapshot_id, self.model.profile, self.preview_digest,
                                    _digest(gap), findings], sort_keys=True,
                                   separators=(',', ':')).encode()).hexdigest()
        return digest, bool(findings)


def evaluate_basis(model, gap):
    return GapEvaluation(model).evaluate(gap)


class DownstreamIndex:
    """Request-local reverse postings for reviewing several source anchors."""
    def __init__(self, model):
        self.postings = {kind: {} for kind in ('Requirement', 'VerificationObligation', 'VerificationPattern', 'Trace')}
        by_kind = getattr(model, 'by_kind', None)
        records = getattr(model, 'records', None) or {}
        for kind, index in self.postings.items():
            rows = by_kind.get(kind, ()) if by_kind is not None else (r for r in records.values() if r.get('kind') == kind)
            for row in rows:
                if kind == 'Requirement':
                    keys = row.get('sourceAnchors') or ()
                elif kind == 'VerificationObligation':
                    keys = (row.get('requirementId'),)
                elif kind == 'VerificationPattern':
                    keys = row.get('requirements') or ()
                else:
                    keys = ((row.get('from') or {}).get('id'),)
                for key in keys:
                    if key is not None:
                        index.setdefault(key, set()).add(row['id'])
        self.records = records

    def rows(self, kind, keys):
        index = self.postings[kind]
        ids = {rid for key in keys for rid in index.get(key, ())}
        return ((rid, self.records[rid]) for rid in ids)


def downstream(model, gap, index=None):
    """RTL and verification standing of what a gap's source anchors feed (GREV-AT-06, GREV-D05, GREV-D06).

    Independent of the gap's own state: a gap that is `resolved` (or `accepted_risk`) says nothing about whether the RTL
    was changed, a verification pattern exists, or anything ran. Nothing here is ever `pass`: no execution evidence is read.
    Statuses: `no_link` (nothing registered), `candidate_only` (links exist but none approved), `approved` (an approved link
    exists; a rejected link never counts). `executed` is always `not_assessed` here."""
    anchors = set(gap.get('sourceAnchorRefs') or ())
    records = getattr(model, 'records', None) or {}
    reviews = getattr(model, 'reviews', None) or {}
    profile = getattr(model, 'profile', None)
    by_kind = getattr(model, 'by_kind', None)
    def rows(kind, keys):
        if index is not None:
            return index.rows(kind, keys)
        if by_kind is not None:
            return ((r['id'], r) for r in by_kind.get(kind, ()))
        return ((rid, r) for rid, r in records.items() if r.get('kind') == kind)
    def applicable(r):
        applicability = r.get('applicability')
        declared = (applicability.get('profiles') if isinstance(applicability, dict)
                    else r.get('profiles', r.get('scope')))
        if 'profileId' in r:
            declared = [r['profileId']]
        return r.get('lifecycle') != 'deprecated' and (not profile or declared is None or profile in declared)
    requirements = sorted(rid for rid, r in rows('Requirement', anchors)
                          if applicable(r)
                          and anchors & set(r.get('sourceAnchors') or ()))
    owned = set(requirements)
    obligations = sorted(rid for rid, r in rows('VerificationObligation', owned)
                         if applicable(r) and r.get('requirementId') in owned)
    patterns = sorted(rid for rid, r in rows('VerificationPattern', owned)
                      if applicable(r)
                      and owned & set(r.get('requirements') or ()))
    valid = getattr(model, 'valid_traces', None)

    def standing(relation, origins):
        # Like the Core (model_loader coverage), only traces that passed validation count; an approved review on a
        # trace that is no longer valid (deprecated endpoint, unresolved anchor, ...) is stale, not approved.
        links = [rid for rid, r in rows('Trace', origins) if applicable(r) and r.get('relation') == relation
                 and (r.get('from') or {}).get('id') in origins and (valid is None or rid in valid)]
        decisions = {rid: (reviews.get(rid) or {}).get('decision') for rid in links}
        live = [rid for rid in links if decisions[rid] != 'rejected']
        approved = [rid for rid in live if decisions[rid] == 'approved']
        by_requirement = dict.fromkeys(requirements, 'no_link')
        for rid in live:
            origin = records[rid]['from']['id']
            owners = [origin] if origin in owned else set(records[origin].get('requirements', ())) & owned
            for req in owners:
                if decisions[rid] == 'approved':
                    by_requirement[req] = 'approved'
                elif by_requirement[req] == 'no_link':
                    by_requirement[req] = 'candidate_only'
        targets, target_count = [], 0
        spans = getattr(model, 'anchor_spans', {})
        resolved = getattr(model, 'resolved', set())
        for rid in sorted(live):
            for ref in records[rid].get('anchors', []):
                aid = ref['anchorId']
                if aid in resolved and aid in spans and aid in records:
                    target_count += 1
                    if len(targets) < 50:
                        targets.append(dict(traceId=rid, anchorId=aid, artifact=records[aid]['artifact'],
                                            span=spans[aid], decision=decisions[rid] or 'proposed'))
        complete = bool(by_requirement) and all(state == 'approved' for state in by_requirement.values())
        status = 'approved' if complete else 'partial' if approved else 'candidate_only' if live else 'no_link'
        return dict(status=status,
                    approvedLinks=sorted(approved), candidateLinks=sorted(set(live) - set(approved)),
                    rejectedLinks=sorted(set(links) - set(live)), byRequirement=by_requirement,
                    targets=targets, targetCount=target_count)
    from sael.analysis.gap_impact import obligation_work, requirement_work
    work = obligation_work(model, dict(obligations=obligations))
    rtl = standing('implemented_by', owned)
    verification = standing('verified_by', owned | set(patterns))
    for axis, entry in (('rtl', rtl), ('verification', verification)):
        scoped = requirement_work(requirements, obligations, work, axis)
        entry['byRequirement'] = {rid: ('candidate_only' if value == 'no_link'
            and entry['byRequirement'].get(rid) != 'no_link' else value) for rid, value in scoped.items()}
        values = list(entry['byRequirement'].values())
        entry['status'] = ('approved' if values and all(v == 'approved' for v in values)
                           else 'partial' if any(v in ('approved', 'partial') for v in values)
                           else 'candidate_only' if 'candidate_only' in values else 'no_link')
    return dict(requirements=requirements, obligations=obligations, patterns=patterns,
                obligationWork=dict(list(work.items())[:50]), obligationWorkCount=len(work),
                rtl=rtl, verification=verification,
                executed='not_assessed',
                note='A resolved or risk-accepted gap does not mean RTL changed, verification exists, or anything passed.')


def view(model, gap_id):
    journal = _journal(model.root)
    try:
        gap, candidate = _candidate(model, gap_id)
    except KeyError:
        if not journal.path.exists():
            raise
        stored = journal.read(gap_id)
        if stored.profile != model.profile:
            raise GapConflict('Profile changed')
        gap = journal.basis(gap_id, stored.revision)
        try:
            digest, present = evaluate_basis(model, gap)
            recheck = dict(available=True, digest=digest, diagnosticPresent=present)
        except GapConflict as error:
            digest, present = None, None
            recheck = dict(available=False, digest=None, diagnosticPresent=None, reason=str(error))
        actions = []
        if recheck['available'] and stored.review == 'confirmed' and stored.disposition in ('open', 'needs_input', 'draft_ready', 'awaiting_change', 'recheck'):
            actions = ['recheck']
            if (stored.disposition == 'recheck' and stored.recheck_snapshot == model.snapshot_id
                    and stored.recheck_digest == digest and not present):
                actions.append('resolve')
        elif recheck['available'] and stored.disposition == 'resolved':
            actions = ['reopen']
        # Keep the historical head for reopening, but never present an old
        # resolution as current after the snapshot or diagnostic changes.
        displayed = stored
        if not recheck['available'] or stored.disposition == 'resolved' and (present or stored.recheck_snapshot != model.snapshot_id
                                                  or stored.recheck_digest != digest):
            displayed = replace(stored, review='stale')
        anchors = {key: anchor for key in gap['sourceAnchorRefs']
                   if (anchor := _source_anchor(model, key)) is not None}
        return dict(gap=dict(gap, archived=True), state=asdict(displayed), currentDigest=stored.digest,
                    actions=actions, snapshotId=model.snapshot_id, profileId=model.profile, anchors=anchors,
                    recheck=recheck, downstream=downstream(model, gap), **_related_evidence(model, anchors))
    try:
        stored = journal.read(gap_id) if journal.path.exists() else candidate
    except KeyError:
        stored = candidate
    state = current_view(stored, stored.revision, candidate.digest, model.profile)
    anchors = {}
    for key in gap['sourceAnchorRefs']:
        anchor = _source_anchor(model, key)
        if anchor is not None:
            anchors[key] = anchor
    basis = anchor_basis(model, gap['sourceAnchorRefs'])
    actions = [action for action in available_actions(state)
               if action != 'confirm' or basis['approvable']]
    drafts = gap_drafts.review_choices(model, gap) if 'draft_ready' in actions else []
    return dict(gap=gap, state=asdict(state), currentDigest=candidate.digest, actions=actions,
                snapshotId=model.snapshot_id, profileId=model.profile, anchors=anchors, drafts=drafts,
                questions=[question_for_manual_gap(gap)],
                basis=basis,
                downstream=downstream(model, gap), **_related_evidence(model, anchors))


def impact_page(model, gap_id, collection, offset=0, limit=50):
    """Read a bounded page of the same snapshot's direct-impact candidates."""
    if collection not in ('requirements', 'obligations', 'patterns', 'rtlLinks', 'verificationLinks', 'obligationWork'):
        raise ValueError('Unknown impact collection')
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError('Invalid page range')
    standing = view(model, gap_id)['downstream']
    if collection == 'obligationWork':
        from sael.analysis.gap_impact import obligation_work
        items = list(obligation_work(model, standing).items())
    elif collection in ('rtlLinks', 'verificationLinks'):
        links = standing['rtl' if collection == 'rtlLinks' else 'verification']
        items = sorted(set(links['approvedLinks'] + links['candidateLinks'] + links['rejectedLinks']))
    else:
        items = standing[collection]
    end = min(offset + limit, len(items))
    return dict(snapshotId=model.snapshot_id, profileId=model.profile, gapId=gap_id,
                collection=collection, total=len(items), offset=offset, items=items[offset:end],
                nextOffset=end if end < len(items) else None, impactType='candidate')


def submit(model, body):
    required = {'id', 'gapId', 'expectedRevision', 'expectedDigest', 'previousActionId',
                'snapshotId', 'profileId', 'action', 'reason', 'relatedRefs',
                'actorId', 'limitedScopeAcknowledged', 'confirmedByUser'}
    if (set(body) not in (required, required | {'expectedCurrentDigest'})
            or body['confirmedByUser'] is not True):
        raise ValueError('Explicit review confirmation required')
    if (not isinstance(body['id'], str) or not re.fullmatch(r'GA-[A-F0-9]{32}', body['id'])
            or not isinstance(body['actorId'], str) or not 1 <= len(body['actorId'].strip()) <= 100
            or not isinstance(body['reason'], str) or not 1 <= len(body['reason'].strip()) <= 2000
            or type(body['expectedRevision']) is not int
            or type(body['limitedScopeAcknowledged']) is not bool
            or not isinstance(body['relatedRefs'], list)
            or not all(isinstance(x, str) for x in body['relatedRefs'])
            or body['action'] not in ('confirm', 'reject', 'request_input', 'reassess',
                                      'accept_risk', 'reopen', 'awaiting_change', 'draft_ready', 'recheck', 'resolve')):
        raise ValueError('Invalid review fields')
    if (body['snapshotId'], body['profileId']) != (model.snapshot_id, model.profile):
        raise GapConflict('Snapshot or profile changed')
    from gap_approval import authorize_local
    authorize_local(model.root, body['actorId'], body['action'])
    journal = _journal(model.root)
    if body['action'] in ('recheck', 'resolve') or (body['action'] == 'reopen' and 'expectedCurrentDigest' in body):
        if not journal.path.exists():
            raise GapConflict('Review unavailable')
        state = journal.read(body['gapId'])
        if state.profile != model.profile:
            raise GapConflict('Profile changed')
        gap = journal.basis(state.gap_id, state.revision)
        digest, present = evaluate_basis(model, gap)
        if body.get('expectedCurrentDigest') != digest:
            raise GapConflict('Recheck basis changed')
        if body['action'] == 'resolve' and present:
            raise GapConflict('Diagnostic remains present')
        action = dict(id=body['id'], gapRef=body['gapId'], gapRevision=body['expectedRevision'],
            gapDigest=body['expectedDigest'], profileId=body['profileId'],
            previousActionId=body['previousActionId'], action=body['action'], reason=body['reason'],
            relatedRefs=[], actorId=body['actorId'], limitedScopeAcknowledged=body['limitedScopeAcknowledged'],
            recheckSnapshotId=model.snapshot_id, evaluationDigest=digest)
        def verify(_, *, limited_scope_required):
            return not limited_scope_required or body['limitedScopeAcknowledged']
        result, applied = journal.submit(action, verify_review=verify, references={},
            snapshot_id=model.snapshot_id, rechecks={digest: (model.snapshot_id, model.profile, state.digest, present)})
        return dict(state=asdict(result), applied=applied)
    gap, candidate = _candidate(model, body['gapId'])
    if body['action'] == 'reassess':
        if not journal.path.exists() or body.get('expectedCurrentDigest') != candidate.digest:
            raise GapConflict('Current candidate changed')
        newer = replace(candidate, revision=body['expectedRevision'] + 1)
        state = journal.advance_version(newer, expected_revision=body['expectedRevision'],
            expected_digest=body['expectedDigest'], expected_head=body['previousActionId'], review_event=body)
        return dict(state=asdict(state), applied=True)
    if 'expectedCurrentDigest' in body:
        raise ValueError('Unexpected current digest')
    counter_refs = {}
    if body['action'] == 'reject':
        if not body['relatedRefs']:
            raise ValueError('Counterevidence source anchor required')
        for key in body['relatedRefs']:
            anchor = model.records.get(key, {})
            artifact = model.records.get(anchor.get('artifact'), {})
            if (key not in model.resolved or anchor.get('kind') != 'Anchor'
                    or artifact.get('artifactKind') != 'spec'
                    or model.profile not in artifact.get('profiles', ())):
                raise ValueError('Resolved specification counterevidence required')
            counter_refs[key] = 'Anchor'
    try:
        state = journal.read(candidate.gap_id)
        initial = None
    except KeyError:
        state = initial = candidate
    if state.digest != candidate.digest or state.profile != candidate.profile:
        raise GapConflict('Gap basis changed')
    if (state.revision, state.digest) != (body['expectedRevision'], body['expectedDigest']):
        raise GapConflict('Gap revision changed')
    refs = {key: model.records[key]['kind'] for key in gap['sourceAnchorRefs']
            if key in model.resolved and key in model.records}
    refs.update({key: 'Case' for key in gap['caseRefs']})
    refs.update(counter_refs)
    if body['action'] == 'draft_ready':
        if len(body['relatedRefs']) != 1:
            raise ValueError('One current local draft revision is required')
        reference = body['relatedRefs'][0]
        gap_drafts.review_reference(model, gap, reference)
        refs[reference] = 'LocalDraft'
    action = dict(id=body['id'], gapRef=body['gapId'], gapRevision=body['expectedRevision'],
        gapDigest=body['expectedDigest'], profileId=body['profileId'],
        previousActionId=body['previousActionId'], action=body['action'], reason=body['reason'],
        relatedRefs=body['relatedRefs'], actorId=body['actorId'],
        limitedScopeAcknowledged=body['limitedScopeAcknowledged'],
        recheckSnapshotId=None, evaluationDigest=None)
    def verify(_, *, limited_scope_required):
        return not limited_scope_required or body['limitedScopeAcknowledged']
    journal.path.parent.mkdir(exist_ok=True)
    result, applied = journal.submit(action, verify_review=verify, references=refs,
                                     snapshot_id=model.snapshot_id, rechecks={},
                                     basis=anchor_basis(model, gap['sourceAnchorRefs']),
                                     initial=initial, gap_basis=gap)
    return dict(state=asdict(result), applied=applied)
