"""Explicit host entry point for a leased verification task.

No launcher or permission is inferred here. Output is staged locally for the
existing output inspection and submission workflow.
"""
import time

from sael.integration.security_confidentiality import check_relative_path
from sael.verification import run_workbench as workbench
from sael.verification.run_ledger import LedgerError
from .subscription_execution_journal import SubscriptionJournal


def execute_for_task(root, snapshot, profile_id, task_id, provider, policy, manifest, launcher,
                     *, retry_of=None, authorized=False, reason=None, **limits):
    """Run only an already leased task with an explicitly supplied isolation host."""
    package = workbench.package(root, snapshot, profile_id, task_id)
    if not package.get('attempt') or not package.get('generation'):
        raise ValueError('active workbench lease required')

    def current(candidate):
        if candidate.get('packageDigest') != package['packageDigest']:
            return False
        ledger = None
        try:
            dg, shard = workbench.load(root, snapshot, profile_id, task_id)
            if dg != package['shardDigest']:
                return False
            ledger = workbench.open_shard(root, dg, shard)
            if ledger is None:
                return False
            row = ledger.db.execute('SELECT task_id FROM attempts WHERE attempt_id=?',
                                    (package['attempt'],)).fetchone()
            if not row or row[0] != task_id:
                return False
            ledger._require_current(package['attempt'], package['generation'], time.time())
            return True
        except (ValueError, RuntimeError, LedgerError, TypeError, KeyError):
            return False
        finally:
            if ledger is not None:
                ledger.close()

    if not current(package):
        raise ValueError('active workbench lease required')
    path = check_relative_path(root, '.sael/verification/subscription-execution.sqlite3')
    path.parent.mkdir(parents=True, exist_ok=True)
    journal = SubscriptionJournal(path)
    journal.register(package, provider, policy, manifest, retry_of=retry_of,
                     authorized=authorized, reason=reason)
    result = journal.run(package, provider, policy, manifest, launcher, lease_current=current, **limits)
    failure = (result.get('metadata') or {}).get('failureReason')
    if result['state'] in ('failed', 'provider_hold') and failure in ('QUOTA_EXHAUSTED', 'RATE_LIMIT'):
        dg, shard = workbench.load(root, snapshot, profile_id, task_id)
        ledger = workbench.open_shard(root, dg, shard)
        if ledger is None:
            raise ValueError('active workbench lease required')
        try:
            row = ledger.db.execute('SELECT task_id FROM attempts WHERE attempt_id=?',
                                    (package['attempt'],)).fetchone()
            if not row or row[0] != task_id or dg != package['shardDigest']:
                raise ValueError('task lease changed')
            ledger.mark_resource_wait(package['attempt'], package['generation'], failure, time.time())
        finally:
            ledger.close()
    if result['state'] == 'cancelled':
        dg, shard = workbench.load(root, snapshot, profile_id, task_id)
        ledger = workbench.open_shard(root, dg, shard)
        if ledger is not None:
            try:
                row = ledger.db.execute('SELECT state,attempt_id,lease_gen FROM tasks WHERE task_id=?',
                                        (task_id,)).fetchone()
                if row and tuple(row) == ('CANCEL_REQUESTED', package['attempt'], package['generation']):
                    ledger.confirm_cancel(task_id, package['attempt'], package['generation'], time.time(),
                                          actor='subscription-host', reason='Worker stop confirmed')
            finally:
                ledger.close()
    return result


def request_task_cancel(root, snapshot, profile_id, task_id, generation, *, actor, reason):
    """Forward a fenced task cancellation to its registered local worker, if any."""
    path = check_relative_path(root, '.sael/verification/subscription-execution.sqlite3')
    if not path.is_file():
        return False
    dg, shard = workbench.load(root, snapshot, profile_id, task_id)
    ledger = workbench.open_shard(root, dg, shard, readonly=True)
    if ledger is None:
        return False
    try:
        row = ledger.db.execute('SELECT state,attempt_id,lease_gen FROM tasks WHERE task_id=?', (task_id,)).fetchone()
        if not row or row['state'] != 'CANCEL_REQUESTED' or row['lease_gen'] != generation:
            return False
    finally:
        ledger.close()
    package = workbench.package(root, snapshot, profile_id, task_id)
    return SubscriptionJournal(path).request_cancel(package, actor=actor, reason=reason)


def inspect_staged(root, snapshot, profile_id, task_id, attempt, *, actor, reason, submit=False):
    """Preview staged output or explicitly submit it through the normal validator.

    Submission validates structure and evidence; semantic approval remains separate.
    """
    if type(submit) is not bool or not isinstance(actor, str) or not actor.strip() or not isinstance(reason, str) or not reason.strip():
        raise ValueError('explicit actor and reason required')
    path = check_relative_path(root, '.sael/verification/subscription-execution.sqlite3')
    if not path.is_file():
        raise ValueError('subscription journal unavailable')
    journal = SubscriptionJournal(path)
    context = dict(snapshot=snapshot, profile=profile_id, task=task_id)
    receipt = journal.submission(attempt, context)
    if receipt is not None:
        return receipt
    status = journal.status(attempt)
    if status['state'] != 'pending_validation':
        raise ValueError('attempt has no successful staged output')
    raw, metadata = journal.raw_result(attempt)
    package = workbench.package(root, snapshot, profile_id, task_id)
    matches = (package.get('attempt') == attempt and package.get('generation') == metadata.get('generation')
               and package.get('packageDigest') == metadata.get('packageDigest'))
    # A crash can occur after the ledger commits but before the journal
    # records its receipt. Recover only from the matching durable ledger
    # receipt and the exact validated output, scoped to this task and version.
    ledger = None
    if not matches:
        try:
            dg, shard = workbench.load(root, snapshot, profile_id, task_id)
            ledger = workbench.open_shard(root, dg, shard)
        except (ValueError, OSError, KeyError) as exc:
            raise ValueError('staged output does not match current task package') from exc
    if ledger is not None:
        try:
            have_checks = ledger.db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='structured_checks'").fetchone()
            recovered = ledger.db.execute("""SELECT r.summary FROM commit_receipts r
                JOIN attempts a ON a.attempt_id=r.attempt_id
                JOIN structured_checks c ON c.attempt=r.attempt_id
                WHERE r.attempt_id=? AND a.task_id=? AND a.state='COMMITTED'
                  AND r.generation=? AND c.generation=? AND c.digest=?""",
                (attempt, task_id, metadata['generation'], metadata['generation'], 'sha256-' + metadata['rawDigest'])
            ).fetchone() if have_checks else None
            if recovered:
                import json
                result = dict(registration=dict(summary=json.loads(recovered[0]), replayed=True))
                return journal.record_submission(attempt, context, result) if submit else dict(
                    headerValid=True, recovered=True, **result)
        finally:
            ledger.close()
    if not matches:
        raise ValueError('staged output does not match current task package')
    result = workbench.action(root, snapshot, profile_id, task_id,
                              'submit-contract' if submit else 'preview-contract', actor, reason,
                              package['shardDigest'], dict(attempt=attempt, generation=metadata['generation'],
                                                          raw=raw.decode('utf-8'), format='jsonl'))
    if submit and isinstance(result.get('registration'), dict):
        return journal.record_submission(attempt, context, result)
    return result
