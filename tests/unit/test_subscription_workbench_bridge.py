import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sael.ai import subscription_workbench_bridge as bridge
from sael.verification.run_ledger import LedgerError


class BridgeTests(unittest.TestCase):
    def test_expired_workbench_lease_never_launches_or_creates_journal(self):
        package = dict(attempt='A', generation=1, shardDigest='D', packageDigest='P')
        ledger = SimpleNamespace(db=SimpleNamespace(execute=lambda *a: SimpleNamespace(fetchone=lambda: ('T',))),
                                 _require_current=lambda *a: (_ for _ in ()).throw(LedgerError('expired')),
                                 close=lambda: None)
        with tempfile.TemporaryDirectory() as root, \
             patch.object(bridge.workbench, 'package', return_value=package), \
             patch.object(bridge.workbench, 'load', return_value=('D', {})), \
             patch.object(bridge.workbench, 'open_shard', return_value=ledger), \
             patch.object(bridge, 'SubscriptionJournal') as journal:
            with self.assertRaisesRegex(ValueError, 'lease'):
                bridge.execute_for_task(root, 'S', 'P', 'T', {}, None, [], None)
            journal.assert_not_called()

    def test_staged_output_uses_normal_validator_and_requires_current_package(self):
        package = dict(attempt='A', generation=2, shardDigest='D', packageDigest='P')
        journal = SimpleNamespace(submission=lambda *_: None, status=lambda _: dict(state='pending_validation'),
            raw_result=lambda _: (b'{}', dict(generation=2, packageDigest='P')))
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / '.sael/verification/subscription-execution.sqlite3'
            path.parent.mkdir(parents=True)
            path.touch()
            with patch.object(bridge, 'SubscriptionJournal', return_value=journal), \
                 patch.object(bridge.workbench, 'package', return_value=package), \
                 patch.object(bridge.workbench, 'action', return_value={'checked': True}) as action:
                self.assertEqual(bridge.inspect_staged(root, 'S', 'P', 'T', 'A', actor='alice', reason='check'),
                                 {'checked': True})
                self.assertEqual(action.call_args.args[4], 'preview-contract')
                bridge.inspect_staged(root, 'S', 'P', 'T', 'A', actor='alice', reason='checked', submit=True)
                self.assertEqual(action.call_args.args[4], 'submit-contract')
                package['packageDigest'] = 'changed'
                with self.assertRaisesRegex(ValueError, 'current task'):
                    bridge.inspect_staged(root, 'S', 'P', 'T', 'A', actor='alice', reason='check')
