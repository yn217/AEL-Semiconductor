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
    return journal.run(package, provider, policy, manifest, launcher, lease_current=current, **limits)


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
    if (package.get('attempt') != attempt or package.get('generation') != metadata.get('generation')
            or package.get('packageDigest') != metadata.get('packageDigest')):
        raise ValueError('staged output does not match current task package')
    result = workbench.action(root, snapshot, profile_id, task_id,
                              'submit-contract' if submit else 'preview-contract', actor, reason,
                              package['shardDigest'], dict(attempt=attempt, generation=metadata['generation'],
                                                          raw=raw.decode('utf-8'), format='jsonl'))
    if submit and isinstance(result.get('registration'), dict):
        return journal.record_submission(attempt, context, result)
    return result
