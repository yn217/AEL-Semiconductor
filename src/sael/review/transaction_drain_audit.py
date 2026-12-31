"""EXT-135 scoped finite-trace drain audit. No timeout or reset policy is inferred.

Uses the existing transaction lifecycle and conservation checks. Expected and
observed events are evaluated separately. Unsupported target kinds stay unknown.
"""
from sael.analysis.transaction_lifecycle import evaluate, key_tuple, check_event
from sael.review.residual_transaction import check_ledger


def audit_drain(events, *, contract, window, test_status=None):
    """Audit one instance/channel/epoch from a known-empty initial state.

    Contract names scopeDigest, instanceRef, channel, epoch, sourceAnchorRefs,
    requiredAtTermination, releaseRequired and optional deadlineRef. Window
    carries observed admissionStopped, observationComplete, initiallyEmpty,
    terminationObserved, deadlineReached and optional stopOrder.
    """
    if not isinstance(events, (list, tuple)) or not isinstance(contract, dict) or not isinstance(window, dict):
        raise ValueError('Events, contract and observation window required')
    if (not isinstance(contract.get('scopeDigest'), str) or not contract['scopeDigest'] or
            not all(isinstance(contract.get(k), str) and contract[k] for k in ('instanceRef', 'channel')) or
            type(contract.get('epoch')) is not int or contract['epoch'] < 0):
        raise ValueError('Pinned instance, channel and epoch required')
    if not isinstance(contract.get('requiredTargets', []), list):
        raise ValueError('Required targets must be a list')
    observed, expected, missing, violations, excluded = [], [], [], [], []
    if not contract.get('sourceAnchorRefs'):
        missing.append('contract_source')
    if window.get('initiallyEmpty') is not True:
        missing.append('initial_state')
    if window.get('observationComplete') is not True:
        missing.append('observation_coverage')
    if window.get('admissionStopped') is not True:
        missing.append('admission_stop')
    if any(t not in ('outstanding', 'transaction_release') for t in contract.get('requiredTargets', [])):
        missing.append('unsupported_quiescence_target')
    if type(contract.get('requiredAtTermination')) is not bool or type(contract.get('releaseRequired')) is not bool:
        missing.append('drain_policy')
    ids = set()
    for event in events:
        errors = check_event(event)
        if errors:
            missing.append('invalid_event:' + str(event.get('id') if isinstance(event, dict) else None))
            continue
        identity = event['origin'], event['id']
        if identity in ids:
            missing.append('duplicate_event:' + event['id'])
            continue
        ids.add(identity)
        key = event['key']
        if (key['instanceRef'], key['channel'], key['epoch']) != (
                contract['instanceRef'], contract['channel'], contract['epoch']):
            excluded.append(event['id'])
            continue
        if event['kind'] == 'reset':
            missing.append('reset_policy_required:' + event['id'])
            continue
        if event['origin'] == 'observed':
            observed.append(event)
        elif event['origin'] == 'expected':
            expected.append(event)
    actual = evaluate(observed)
    reference = evaluate(expected)
    by_key = {key_tuple(e): [] for e in observed}
    for event in observed:
        by_key[key_tuple(event)].append(event)
    pending, aborted, cancelled, errors, unreleased = [], [], [], [], []
    for tx in actual['transactions']:
        key = tuple(tx['transactionKey'])
        for finding in tx['findings']:
            if finding['status'] == 'fail':
                violations.append(finding)
            elif finding['status'] == 'unknown':
                missing.append(finding['obligationRef'])
        if not tx['accepted']:
            continue
        if tx['state'] == 'accepted':
            pending.append(list(key))
        elif tx['state'] == 'aborted':
            terminal = next((e for e in by_key[key] if e['kind'] in ('abort', 'complete')
                             and e.get('terminalKind') == 'aborted'), {})
            (cancelled if terminal.get('terminationDisposition') == 'cancelled' else aborted).append(list(key))
        elif tx['state'] == 'error':
            errors.append(list(key))
        if tx['state'] != 'accepted' and not tx['released']:
            unreleased.append(list(key))
    stop = window.get('stopOrder')
    if type(stop) is int and window.get('admissionStopped') is True:
        for event in observed:
            if event['kind'] == 'accept':
                if type(event.get('order')) is not int:
                    missing.append('accept_order:' + event['id'])
                elif event['order'] > stop:
                    violations.append(dict(kind='admission_after_stop', eventRef=event['id']))
    elif window.get('admissionStopped') is True:
        missing.append('admission_stop_order')
    counts = actual['counts']
    count_check = check_ledger(contract['scopeDigest'], contract['epoch'],
        quiescence_observed=not pending and not unreleased, test_status=test_status,
        initialPending=0, accepted=counts['accepted'], completed=counts['success'] + counts['error'],
        aborted=len(aborted), cancelled=len(cancelled), residual=len(pending))
    # The count-only helper treats residuals as failure. Until a contractual
    # deadline, use only its conservation check, and keep terminal errors separate.
    ledger = dict(conservationStatus='fail' if count_check['kind'] == 'ledger_mismatch' else 'pass',
                  errorTerminations=len(errors))
    if count_check['kind'] == 'ledger_mismatch':
        violations.append(count_check)
    expected_keys = {tuple(t['transactionKey']) for t in reference['transactions'] if t['accepted']}
    observed_keys = {tuple(t['transactionKey']) for t in actual['transactions'] if t['accepted']}
    if contract.get('compareExpectedAccepts') is True:
        if not expected:
            missing.append('expected_ledger')
        elif window.get('observationComplete') is True:
            for key in sorted(expected_keys ^ observed_keys, key=repr):
                violations.append(dict(kind='acceptance_mismatch', transactionKey=list(key)))
        else:
            missing.append('acceptance_comparison')
    deadline = bool(contract.get('deadlineRef')) and window.get('deadlineReached') is True
    at_end = contract.get('requiredAtTermination') is True and window.get('terminationObserved') is True
    outstanding = bool(pending or (contract.get('releaseRequired') is True and unreleased))
    if outstanding and (deadline or at_end) and window.get('observationComplete') is True:
        violations.append(dict(kind='pending_transaction' if pending else 'resource_leak',
                               transactionKeys=pending if pending else unreleased))
    if test_status in ('fail', 'failed', 'error'):
        violations.append(dict(kind='test_execution_failure'))
    if violations:
        status = 'fail'
    elif missing:
        status = 'unknown'
    elif outstanding or not window.get('terminationObserved'):
        status = 'pending'
    elif aborted or cancelled:
        status = 'aborted'
    elif errors:
        status = 'unknown'
        missing.append('error_terminal_disposition')
    elif test_status not in ('success', 'pass'):
        status = 'unknown'
    else:
        status = 'quiescent_scoped' if counts['accepted'] else 'not_applicable'
    return dict(scopeDigest=contract['scopeDigest'], epoch=contract['epoch'], status=status,
        pending=pending, aborted=aborted, cancelled=cancelled, errorTerminated=errors, unreleased=unreleased,
        expectedCounts=reference['counts'], observedCounts=counts, ledger=ledger,
        violations=violations, missingEvidence=sorted(set(missing)), excludedEventRefs=excluded,
        candidate=True, behaviorVerified=False)
