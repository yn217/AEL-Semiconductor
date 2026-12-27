"""SEC-015 local negative decisions, evidence validation and independent review."""
import json
import sqlite3
import time

import ai_task_planner as planner
import negative_decision as nd

SCHEMA = """
CREATE TABLE IF NOT EXISTS negative_entries (key TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS negative_rules (key TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS negative_history (seq INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL,
 actor TEXT NOT NULL, reason TEXT NOT NULL, at REAL NOT NULL, body TEXT NOT NULL);
"""


def context(root, shard, ledger):
    import run_workbench as rw
    candidates, sources = {}, {}
    for row in ledger.db.execute('SELECT task_id,key,payload FROM results ORDER BY task_id,key'):
        record = json.loads(row['payload']).get('outputRecord') or {}
        if record.get('disposition') not in nd.NEGATIVE:
            continue
        task = next(t for t in shard['plan']['tasks'] if t['taskId'] == row['task_id'])
        entry = next(e for e in task['primary'] if rw.key(e) == row['key'])
        ident = planner.digest([row['task_id'], row['key']])
        candidates[ident] = dict(id=ident, taskId=row['task_id'], obligationId=row['key'],
            occurrenceId=entry['occurrenceId'], perspectiveId=entry['perspectiveId'],
            perspectiveRevision=entry.get('perspectiveRevision', entry.get('packRevision')),
            disposition=record['disposition'], inputDigest=task['inputDigest'], passId=task['passId'])
    # Only material actually available in the immutable shard can be cited.
    from security_confidentiality import check_relative_path
    import planner_workbench as wb
    name = '.sael/coverage/identity.sqlite3'
    path = check_relative_path(root, name)
    for suffix in ('-wal', '-shm'):
        check_relative_path(root, name + suffix)
    db = wb.readonly(path)
    try:
        for oid, ref in shard['occurrenceRefs'].items():
            if ref.get('status') != 'available':
                continue
            row = db.execute('SELECT text FROM occurrences WHERE occurrence_id=? AND content_hash=?',
                             (oid, ref['digest'])).fetchone()
            if row and row[0] is not None:
                sources[oid] = dict(text=row[0], version=ref['version'], digest=ref['digest'],
                                    locatorRef=rw.locator_ref(oid, ref))
    finally:
        db.close()
    return candidates, sources


def evaluate(root, shard, ledger, operation, actor, reason, payload):
    candidates, sources = context(root, shard, ledger)
    have = ledger.db.execute("SELECT 1 FROM sqlite_master WHERE name='negative_entries'").fetchone()
    entries, rules = {}, {}
    if have:
        entries = {r[0]: json.loads(r[1]) for r in ledger.db.execute('SELECT key,body FROM negative_entries')}
        rules = {r[0]: json.loads(r[1]) for r in ledger.db.execute('SELECT key,body FROM negative_rules')}
    # Changes to source, input, profile or perspective never inherit approval.
    for ident, item in entries.items():
        if ident not in candidates or item['basis'] != candidates[ident]:
            item['state'] = 'STALE'

    def checked_evidence(items):
        if not isinstance(items, dict) or not items:
            raise ValueError('explicit source evidence required')
        for eid, ev in items.items():
            if not isinstance(eid, str) or not eid or not isinstance(ev, dict):
                raise ValueError('invalid evidence')
            src = sources.get(ev.get('occurrenceId'))
            if not src or ev.get('locatorRef') != src['locatorRef'] or not isinstance(ev.get('quote'), str) or \
                    not ev['quote'].strip() or ev['quote'] not in src['text']:
                raise ValueError('source evidence mismatch')
        return items

    if not isinstance(payload, dict):
        payload = {}
    command = payload.get('command')
    change = None
    if command:
        kind = command.get('kind')
        if kind == 'rule':
            rule = command['rule']
            if not isinstance(rule.get('id'), str) or not rule['id'] or rule['id'] in rules:
                raise ValueError('new immutable rule id required')
            checked_evidence(rule.get('evidence'))
            for fact in rule.get('facts', {}).values():
                if not isinstance(fact, dict) or not fact.get('evidenceRef') in rule['evidence'] or 'value' not in fact:
                    raise ValueError('fact evidence required')
            if not any(c['perspectiveId'] == rule.get('perspectiveId') and
                       c['perspectiveRevision'] == rule.get('perspectiveRevision') for c in candidates.values()):
                raise ValueError('rule perspective mismatch')
            facts = {k: dict(value=v['value'], approved=True) for k, v in rule['facts'].items()}
            outcome = nd.evaluate_condition(rule['appliesWhen'], facts)
            rule = dict(rule, approvedBy=actor, outcome=outcome, profileId=shard['plan']['profileId'],
                        scopeDigest=shard['plan']['scopeDigest'])
            rules[rule['id']] = rule
            change = ('rule', rule['id'], rule)
        else:
            ident = command.get('id')
            if ident not in candidates:
                raise ValueError('negative obligation unavailable')
            candidate = candidates[ident]
            previous = entries.get(ident)
            if kind == 'propose':
                if previous and previous['state'] != 'REOPENED':
                    raise ValueError('reopen the previous decision before replacing it')
                evidence = checked_evidence(command.get('evidence'))
                nd_data = command.get('negativeDecision')
                if not isinstance(nd_data, dict):
                    raise ValueError('negative decision required')
                decision = dict(obligationId=candidate['obligationId'], occurrenceId=candidate['occurrenceId'],
                    perspectiveId=candidate['perspectiveId'], perspectiveRevision=candidate['perspectiveRevision'],
                    disposition=candidate['disposition'], negativeDecision=nd_data, reviewState='PENDING')
                ctx = dict(occurrences=sources, perspectives={candidate['perspectiveId']: candidate['perspectiveRevision']},
                           evidence=evidence)
                issues = nd.decision_issues(decision, ctx)
                if nd_data.get('scope') != 'LOCAL_OCCURRENCE':
                    issues.append('cross_scope_search_proof_required')
                elif set(nd_data.get('searchedOccurrenceRefs') or []) != {candidate['occurrenceId']}:
                    issues.append('local_scope_mismatch')
                if any(o not in sources for o in nd_data.get('searchedOccurrenceRefs', [])):
                    issues.append('unavailable_search_scope')
                if nd_data.get('unresolvedReferenceRefs'):
                    issues.append('unresolved_references')
                if nd_data.get('reasonCode') in ('REFERENCE_UNRESOLVED', 'SOURCE_UNREADABLE',
                        'SEARCH_INCOMPLETE', 'AMBIGUOUS_SCOPE', 'CONFLICTING_EVIDENCE'):
                    issues.append('reason_requires_context_or_resolution')
                task = next(t for t in shard['plan']['tasks'] if t['taskId'] == candidate['taskId'])
                delivered = {e['occurrenceId'] for e in task['primary'] + task['supplementary']
                             if e.get('status', 'AVAILABLE') == 'AVAILABLE' and e['occurrenceId'] in sources}
                source = shard['occurrenceRefs'].get(candidate['occurrenceId'], {})
                unresolved = [r['occurrenceId'] for r in source.get('requires', [])
                              if r.get('required') and r['occurrenceId'] not in delivered]
                if unresolved:
                    issues.append('required_context_not_delivered')
                if candidate['disposition'] == 'NOT_APPLICABLE':
                    rule = rules.get(nd_data.get('applicabilityRuleRef'))
                    if not rule or rule['scopeDigest'] != shard['plan']['scopeDigest']:
                        issues.append('unknown_applicability_rule')
                    else:
                        facts = {k: dict(value=v['value'], approved=True) for k, v in rule['facts'].items()}
                        issues.extend(nd.applicability_issues(decision, {rule['id']: rule}, facts))
                invalid = {'invalid_schema', 'invalid_scope', 'invalid_reason_code', 'empty_reason',
                           'no_evidence', 'unknown_evidence', 'quote_not_in_source', 'local_scope_mismatch'}
                state = 'INVALID' if invalid.intersection(issues) else ('NEEDS_CONTEXT' if issues else 'REVIEW_PENDING')
                item = dict(basis=candidate, decision=decision, evidence=evidence, issues=sorted(set(issues)),
                            state=state, proposedBy=actor, independent=None,
                            searchTrace=dict(deliveredBy='harness', targetSet=[candidate['occurrenceId']],
                                fetched=[candidate['occurrenceId']] if candidate['occurrenceId'] in delivered else [],
                                unfetched=[] if candidate['occurrenceId'] in delivered else [candidate['occurrenceId']],
                                truncated=False, topK=None, unresolvedRequired=unresolved),
                            transitions=['PROPOSED', state] if issues else ['PROPOSED', 'VALIDATED', 'REVIEW_PENDING'])
            elif kind == 'independent':
                if not previous or previous['state'] != 'REVIEW_PENDING' or actor == previous['proposedBy']:
                    raise ValueError('independent reviewer and pending decision required')
                observation = command.get('observation')
                if not isinstance(observation, dict) or type(observation.get('found')) is not bool:
                    raise ValueError('independent observation required')
                ev = checked_evidence(observation.get('evidence'))
                task = next(t for t in shard['plan']['tasks'] if t['taskId'] == candidate['taskId'])
                allowed = {candidate['occurrenceId']} | {e['occurrenceId'] for e in task['supplementary']
                          if e.get('status', 'AVAILABLE') == 'AVAILABLE'}
                if any(e['occurrenceId'] not in allowed for e in ev.values()):
                    raise ValueError('independent evidence outside review scope')
                comparison = nd.compare_review(previous['decision'], dict(found=observation['found'], evidenceRefs=list(ev)))
                item = dict(previous, independent=dict(observation=observation, reviewer=actor, comparison=comparison))
            elif kind == 'decide':
                state = command.get('state')
                if not previous or previous['state'] != 'REVIEW_PENDING' or not previous.get('independent') or \
                        actor == previous['proposedBy'] or state not in ('APPROVED', 'REJECTED', 'NEEDS_CONTEXT'):
                    raise ValueError('independent evidence and human decision required')
                if state == 'APPROVED' and previous['independent']['comparison'] != 'AGREE':
                    raise ValueError('independent disagreement requires reanalysis')
                item = dict(previous, state=state, decidedBy=actor, deciderKind='human')
            elif kind == 'reopen':
                if not previous or previous['state'] == 'REOPENED':
                    raise ValueError('decision unavailable')
                item = dict(previous, state='REOPENED', independent=None)
            elif kind == 'rediscover':
                if not previous or not isinstance(command.get('statement'), str) or not command['statement'].strip():
                    raise ValueError('new requirement candidate and previous decision required')
                ev = checked_evidence(command.get('evidence'))
                item = dict(previous, state='REOPENED', newRequirementCandidate=dict(
                    statement=command['statement'], evidence=ev, proposedBy=actor, reviewState='PENDING'))
            else:
                raise ValueError('unknown negative operation')
            entries[ident] = item
            change = ('entry', ident, item)
    distributions = []
    for row in ledger.db.execute('SELECT payload FROM results'):
        record = json.loads(row['payload']).get('outputRecord') or {}
        if record.get('disposition'):
            distributions.append(record['disposition'])
    states = [entries.get(k, {}).get('state', 'PROPOSED') for k in candidates]
    from collections import Counter
    expected = ledger.db.execute('SELECT COUNT(*) FROM obligations').fetchone()[0]
    stats = nd.coverage(expected, Counter(distributions), Counter(states),
        [e['decision']['negativeDecision']['reasonCode'] for e in entries.values()])
    stats.update(states=dict(Counter(states)), dispositions=dict(Counter(distributions)),
                 additionalRequirementFound=sum(e.get('independent', {}).get('comparison') == 'REQUIREMENT_FOUND'
                    for e in entries.values() if e.get('independent')))
    token = planner.digest([entries, rules, candidates, change, actor, reason])
    return dict(candidates=candidates, entries=entries, rules=rules, coverage=stats, previewDigest=token), change


def action(root, shard, ledger, operation, actor, reason, payload):
    try:
        result, change = evaluate(root, shard, ledger, operation, actor, reason, payload)
    except (TypeError, KeyError, AttributeError, RecursionError) as exc:
        raise ValueError('invalid negative decision payload') from exc
    if operation == 'negative-packet':
        ident = (payload or {}).get('id')
        candidate = result['candidates'].get(ident)
        if not candidate:
            raise ValueError('negative obligation unavailable')
        _, sources = context(root, shard, ledger)
        task = next(t for t in shard['plan']['tasks'] if t['taskId'] == candidate['taskId'])
        import run_workbench as rw
        entry = next(e for e in task['primary'] if rw.key(e) == candidate['obligationId'])
        question = shard['obligationRefs'].get(planner.canonical([entry['occurrenceId'], entry['perspectiveId'],
            entry.get('perspectiveRevision', entry.get('packRevision'))]), {}).get('question')
        return dict(id=ident, occurrenceId=candidate['occurrenceId'], perspectiveId=candidate['perspectiveId'],
                    perspectiveRevision=candidate['perspectiveRevision'], inputDigest=candidate['inputDigest'],
                    occurrence=sources.get(candidate['occurrenceId']), question=question,
                    context=[dict(occurrenceId=e['occurrenceId'], source=sources.get(e['occurrenceId']))
                             for e in task['supplementary'] if e['occurrenceId'] in sources],
                    instruction='原文と観点を独立に確認し、発見有無と引用を返す')
    if operation == 'negative-save':
        if not change or (payload or {}).get('previewDigest') != result['previewDigest']:
            raise ValueError('negative preview changed')
        ledger.db.executescript(SCHEMA)
        with ledger._tx():
            fresh, _ = evaluate(root, shard, ledger, operation, actor, reason, payload)
            if fresh['previewDigest'] != result['previewDigest']:
                raise ValueError('negative state changed')
            typ, ident, body = change
            table = 'negative_rules' if typ == 'rule' else 'negative_entries'
            ledger.db.execute('INSERT OR REPLACE INTO ' + table + ' VALUES(?,?)', (ident, json.dumps(body, ensure_ascii=False)))
            ledger.db.execute('INSERT INTO negative_history(key,actor,reason,at,body) VALUES(?,?,?,?,?)',
                              (ident, actor, reason, time.time(), json.dumps(body, ensure_ascii=False)))
    return result
