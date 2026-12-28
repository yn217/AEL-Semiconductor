"""Normalize docs/45 candidate vocabulary before using the single Core evaluator."""
from . import interrupt_contract as core, interrupt_model

_MASK = {'before_pending': 'pending_gate', 'pending': 'pending_gate', 'pending_gate': 'pending_gate',
         'notify': 'notify_gate', 'notify_gate': 'notify_gate', 'notification_only': 'notify_gate'}
_POLARITY = {'active_high': 'high', 'active_low': 'low', 'high': 'high', 'low': 'low'}
_REN = {'renotify': 're_pend', 'no_renotify': 'stay_clear', 're_pend': 're_pend', 'stay_clear': 'stay_clear'}


def analyze_interrupt_source(source, facts, trace, *, snapshot, profile, cross_checks=None, samples=None, sample_scope=None):
    """Use explicitly anchored, scoped facts for rules absent from §9.1.

    Facts may specify clearSetPriority, levelRenotify or resetPending.
    A textual clear rule alone does not establish clear/set priority.
    """
    if not snapshot or not profile:
        return dict(status='unknown', reason='scope_undefined')
    if interrupt_model.check_record(source):
        return dict(status='blocked', findings=interrupt_model.check_record(source))
    if source['kind'] != 'InterruptSource':
        return dict(status='blocked', reason='not_interrupt_source')
    if (source['snapshotId'], source['profileId']) != (snapshot, profile):
        return dict(status='stale', reason='scope_mismatch')
    facts = facts or {}
    anchors = list(source['sourceAnchorRefs'])
    spec = dict(triggerKind=source['triggerKind'] if source['triggerKind'] in core.TRIGGERS else None,
                polarity=_POLARITY.get(source['polarity']) if isinstance(source['polarity'], str) else None,
                maskStage=_MASK.get(source['maskStage']) if isinstance(source['maskStage'], str) else None,
                domainRef=source['domainRef'] if isinstance(source['domainRef'], str) else None,
                sourceAnchorRefs=anchors,
                clearRule=source['clearRule'] if isinstance(source['clearRule'], str) else None)
    spec['levelRenotify'] = _REN.get(spec['clearRule'])
    for field in ('clearSetPriority', 'levelRenotify', 'resetPending'):
        fact = facts.get(field)
        if (isinstance(fact, dict) and (fact.get('snapshotId'), fact.get('profileId')) == (snapshot, profile)
                and isinstance(fact.get('sourceAnchorRefs'), list) and fact['sourceAnchorRefs']
                and all(isinstance(a, str) and a for a in fact['sourceAnchorRefs'])):
            value = fact.get('value')
            allowed = (value in core.CLEAR_SET if field == 'clearSetPriority' else
                       value in core.LEVEL_RENOTIFY if field == 'levelRenotify' else type(value) is int and value in (0, 1))
            if allowed:
                spec[field] = value
                anchors.extend(fact['sourceAnchorRefs'])
    # The evaluator models sticky pending. Do not apply it to an unstated or
    # unsupported pending rule.
    supported = source['pendingRule'] in ('set_on_event', 'sticky') if isinstance(source['pendingRule'], str) else False
    findings = core.check_source(spec, **(cross_checks or {}))
    if not supported:
        findings.append(dict(code='PENDING_RULE_UNKNOWN', status='unknown', sourceAnchorRefs=sorted(set(anchors))))
    rows = core.trace_view(spec, trace, sorted(set(anchors))) if supported else []
    comparison = None
    if supported and samples is not None:
        scope = sample_scope if isinstance(sample_scope, dict) else {}
        comparison = core.compare_sampled_trace(spec, trace, samples, snapshot=snapshot, profile=profile,
            sample_snapshot=scope.get('snapshotId'), sample_profile=scope.get('profileId'), anchors=sorted(set(anchors)))
    return dict(status='candidate' if supported else 'unknown', sourceId=source['id'],
                snapshot=snapshot, profile=profile, rules=spec, findings=findings,
                observations=rows, sampleComparison=comparison, behaviorVerified=False)
