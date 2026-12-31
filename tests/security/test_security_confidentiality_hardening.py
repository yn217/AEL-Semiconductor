"""Regression checks for secure file access, argument allowlists and redaction."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import security_confidentiality as security


class Hardening(unittest.TestCase):
    def test_malformed_send_scope_and_clock_are_denied(self):
        from datetime import datetime
        policy = security.parse_policy(dict(id='p', allowedProviderIds=['provider'],
            allowedArtifactIds=['a'], allowedClassification=['internal'], allowExternal=True,
            expiresAt='2099-01-01T00:00:00Z', approvalRef='review'))
        self.assertEqual(security.check_send(policy, 'provider', 'a', 'internal'), ['invalid-send-scope'])
        self.assertEqual(security.check_send(policy, 'provider', ['a'], 'internal', datetime(2026, 1, 1)),
                         ['current-time-unknown'])

    def test_checked_open_regular_file_and_reject_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'project'
            root.mkdir()
            (root / 'source').write_bytes(b'allowed')
            with security.open_checked(root, 'source') as stream:
                self.assertEqual(stream.read(), b'allowed')
            for path in ('../outside', r'..\outside', r'\\?\C:\outside', 'source:stream'):
                with self.assertRaises(ValueError):
                    security.open_checked(root, path)

    def test_allowlist_covers_positional_arguments(self):
        allowed = {'tool': {'--version', 'approved-script.py'}}
        self.assertEqual(security.check_external_args(['tool', 'approved-script.py'], allowed)[1], 'approved-script.py')
        with self.assertRaises(ValueError):
            security.check_external_args(['tool', 'unapproved-script.py'], allowed)

    def test_unknown_ratio_and_json_secret(self):
        self.assertEqual(security.check_limits(10, 0, 1, {'maxRatio': 10})['maxRatio'], 'unknown')
        value = security.redact('{"api_key":"private-value", "password":"other-value"}')
        self.assertNotIn('private-value', value)
        self.assertNotIn('other-value', value)
