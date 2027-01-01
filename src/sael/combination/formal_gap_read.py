"""Read projections of registered GapRecords, keeping their declared kinds intact."""
from contextlib import closing
import json
import sqlite3

from sael.source.model_loader import digest, safe_path

GROUPS = {
    'spec_missing': 'spec_missing',
    'missing_expected': 'undefined',
    'evidence_unconfirmed': 'basis_unconfirmed',
    'incomplete_search': 'basis_unconfirmed',
    'conflict': 'conflict',
    'conflicting_rules': 'conflict',
}


def registered_gaps(model):
    rows = []
    tables = {}
    for record in getattr(model, 'by_kind', {}).get('GapRecord', ()):
        if record['profileId'] != model.profile or record['lifecycle'] == 'deprecated':
            continue
        kind = record['gapKind']
        group = GROUPS.get(kind, 'other')
        scope = record['searchScope']
        incomplete = kind == 'spec_missing' and (
            bool(scope['missingUnitRefs']) or not scope['inspectedUnitRefs'])
        if incomplete:
            group = 'basis_unconfirmed'
        targets = record['targets']
        cases = sorted({t['caseRef'] for t in targets if t['kind'] == 'interaction_expectation'})
        expectations = sorted({t['expectationId'] for t in targets if t['kind'] == 'interaction_expectation'})
        anchors = {}
        for key in record['sourceAnchorRefs']:
            if (key in model.resolved and key in model.anchor_spans
                    and model.records.get(key, {}).get('kind') == 'Anchor'):
                anchors[key] = dict(artifact=model.records[key]['artifact'], span=model.anchor_spans[key])
        rules = []
        if group == 'conflict':
            for target in targets:
                rule = dict(target=target, available=False)
                if target['kind'] == 'interaction_expectation':
                    case_id = target['caseRef']
                    case = model.records.get(case_id) or {}
                    if (case_id in model.resolved and case.get('kind') == 'InteractionCase'
                            and case.get('profileId') == model.profile and case.get('lifecycle') != 'deprecated'):
                        matches = [e for e in case.get('expectations', ()) if e['id'] == target['expectationId']]
                        if len(matches) == 1:
                            rule.update(available=True, expectation=matches[0])
                elif target['kind'] == 'decision_cell':
                    from sael.combination.canonical_combination_read import table
                    key = target['tableRef']
                    if key not in tables:
                        tables[key] = table(model, key) if key in model.resolved else None
                    if tables[key]:
                        try:
                            cell = tables[key][1].cell_at(target['selections'], target['outputId'])
                        except ValueError:
                            pass
                        else:
                            rule.update(available=True, cell=cell)
                rules.append(rule)
        rows.append(dict(id=record['id'], formal=True, group=group, gapKind=kind,
                         gapClass=group, caseRefs=cases, expectationRefs=expectations,
                         sourceAnchorRefs=record['sourceAnchorRefs'], expectations=[],
                         snapshotId=model.snapshot_id, profileId=model.profile,
                         lifecycle=record['lifecycle'], scopeIncomplete=incomplete,
                         reason=record['reason'], searchScope=scope, targets=targets, anchors=anchors,
                         conflictRules=rules))
    return sorted(rows, key=lambda row: row['id'])


def registered_gap_page_basis(model):
    """Cache immutable snapshot projections; review heads remain live."""
    rows = getattr(model, '_registered_gap_projection', None)
    if rows is None:
        rows = registered_gaps(model)
        model._registered_gap_projection = rows
    # The HTTP layer adds live review fields to its own copies.
    return [dict(row) for row in rows]


def registered_gap_reviews(model, gaps):
    """Read canonical review heads without creating or modifying the journal.

    A record lifecycle alone does not establish a human approval. A head
    bound to an older revision or digest is stale even if it was confirmed.
    """
    path = safe_path(model.root, '.sael-workbench/canonical-gap-actions.sqlite')
    for suffix in ('-journal', '-wal', '-shm'):
        safe_path(model.root, '.sael-workbench/canonical-gap-actions.sqlite' + suffix)
    if not path.exists():
        return {}
    ids = list(dict.fromkeys(gap['id'] for gap in gaps))
    if not ids:
        return {}
    heads = {}
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        try:
            # Bound both SQLite parameters and work to the requested page.
            for start in range(0, len(ids), 500):
                batch = ids[start:start + 500]
                marks = ','.join('?' for _ in batch)
                heads.update(db.execute('SELECT gap_id,state FROM gap_state WHERE gap_id IN (' + marks + ')', batch))
        except sqlite3.OperationalError as error:
            if 'no such table: gap_state' in str(error):
                return {}
            raise
    result = {}
    for gap in gaps:
        if gap['id'] not in heads:
            continue
        state = json.loads(heads[gap['id']])
        record = model.records[gap['id']]
        matches = (state['revision'], state['digest'], state['profile']) == (
            record['revision'], digest(record), model.profile)
        if state['disposition'] == 'resolved' and state.get('recheck_snapshot') != model.snapshot_id:
            matches = False
        result[gap['id']] = dict(review=state['review'] if matches else 'stale',
                                 disposition=state['disposition'] if matches else None,
                                 head=state['head'] if matches else None)
    return result


def registered_gap_detail(model, gap_id, after=0):
    """Read the canonical head and paged audit history for a registered gap."""
    from sael.combination.gap_journal import GapJournal
    record = model.records.get(gap_id)
    if (not record or record.get('kind') != 'GapRecord' or record['profileId'] != model.profile
            or record['lifecycle'] == 'deprecated'):
        raise KeyError(gap_id)
    heads = registered_gap_reviews(model, [record])
    path = safe_path(model.root, '.sael-workbench/canonical-gap-actions.sqlite')
    entries, next_seq = GapJournal(path).history_page(gap_id, after)
    state = heads.get(gap_id, dict(review='candidate', disposition='open', head=None))
    anchors = {}
    if not after:
        for key in record['sourceAnchorRefs']:
            anchor = model.records.get(key, {})
            if key in model.resolved and key in model.anchor_spans and anchor.get('kind') == 'Anchor':
                artifact = anchor['artifact']
                anchors[key] = dict(artifact=artifact, span=model.anchor_spans[key],
                                    hash=getattr(model.sources.get(artifact), 'hash', None))
    from sael.combination.combination_preview import related_links, related_patterns, related_execution_evidence
    related = dict(relatedLinks=related_links(model, anchors), relatedPatterns=related_patterns(model, anchors),
                   relatedEvidence=related_execution_evidence(model, anchors))
    evaluation = None
    if not after:
        from sael.review.gap_recheck import evaluate_registered
        from sael.analysis.gap_review import GapConflict
        try:
            value, present = evaluate_registered(model, record)
            evaluation = dict(digest=value, diagnosticPresent=present)
        except GapConflict as exc:
            evaluation = dict(unavailableReason=str(exc))
    return dict(snapshotId=model.snapshot_id, profileId=model.profile, gapId=gap_id,
                revision=record['revision'], digest=digest(record),
                state=state, actions=registered_gap_actions(model, gap_id, state['head']) if not after else [],
                history=entries, next=next_seq, formal=True, evaluation=evaluation, anchors=anchors, **related)


def registered_gap_actions(model, gap_id, head):
    """List current registered actions for this head; never synthesize approvals."""
    from sael.combination.gap_record import gap_action_issues
    record = model.records[gap_id]
    expected = digest(record)
    index = getattr(model, '_registered_gap_action_index', None)
    if index is None:
        index = {}
        for action in getattr(model, 'by_kind', {}).get('GapAction', ()):
            index.setdefault((action.get('gapRef'), action.get('previousActionId')), []).append(action)
        model._registered_gap_action_index = index
    actions = []
    for action in index.get((gap_id, head), ()):
        if action.get('action') in ('recheck', 'resolve'):
            from sael.review.gap_recheck import evaluate_registered
            from sael.analysis.gap_review import GapConflict
            try:
                value, present = evaluate_registered(model, record)
            except GapConflict:
                continue
            if (action.get('recheckSnapshotId') != model.snapshot_id
                    or action.get('evaluationDigest') != value
                    or action['action'] == 'resolve' and present):
                continue
        if not gap_action_issues(model, action, record, expected, registered=True):
            actions.append({key: action[key] for key in ('id', 'action', 'reason')})
    return sorted(actions, key=lambda item: item['id'])[:100]
