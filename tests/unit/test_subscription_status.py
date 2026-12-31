import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from subscription_status import read_status


def rep(**kw):
    r = {'routeId': 'fake-cli', 'method': 'cli', 'authenticated': True,
         'contractActive': True, 'usageAllowed': True,
         'capabilities': ['local-bundle-export', 'answer-import']}
    r.update(kw)
    return r


class SubscriptionStatusTest(unittest.TestCase):
    def test_capabilities_must_be_reported_and_are_not_verified(self):
        result = read_status(rep(capabilities=['answer-import']))
        self.assertEqual(result['capabilities'], ['answer-import'])
        self.assertEqual(result['capabilityBasis'], 'probe-report-unverified')
        self.assertEqual(read_status(rep(capabilities=[]))['status'], 'blocked')
        self.assertEqual(read_status(rep(capabilities=['send']))['status'], 'blocked')

    def test_available(self):
        r = read_status(rep())
        self.assertEqual((r['status'], r['reasons']), ('available', []))
        self.assertEqual((r['billing'], r['sent']), ('none', False))
        self.assertEqual(r['capabilities'], ['local-bundle-export', 'answer-import'])

    def test_unconnected(self):
        self.assertEqual(read_status(rep(authenticated=False))['status'], 'unconnected')

    def test_out_of_terms(self):
        self.assertEqual(read_status(rep(contractActive=False))['status'], 'out-of-terms')
        self.assertEqual(read_status(rep(usageAllowed=False))['status'], 'out-of-terms')

    def test_no_permitted_method_blocked(self):
        r = read_status(rep(method='web-scrape'))
        self.assertEqual(r['status'], 'blocked')
        self.assertIn('no-permitted-method', r['reasons'])

    def test_manual_import_needs_no_api_key(self):
        self.assertEqual(read_status(rep(method='file-import'))['status'], 'available')

    def test_paid_fallback_and_credentials_blocked(self):
        self.assertIn('paid-fallback-forbidden', read_status(rep(paidApiFallback=True))['reasons'])
        r = read_status(rep(token='SECRET123'))
        self.assertEqual(r['status'], 'blocked')
        self.assertNotIn('SECRET123', str(r))

    def test_invalid_inputs(self):
        self.assertEqual(read_status(None)['status'], 'blocked')
        self.assertEqual(read_status(rep(authenticated='yes'))['status'], 'blocked')
        self.assertEqual(read_status(rep(routeId=1))['status'], 'blocked')
        self.assertEqual(read_status(rep(paidApiFallback='false'))['status'], 'blocked')
        self.assertIsNone(read_status(rep(routeId='secret key here'))['routeId'])


if __name__ == '__main__':
    unittest.main()
