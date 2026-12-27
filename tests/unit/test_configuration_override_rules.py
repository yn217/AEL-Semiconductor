from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import configuration_contract as cfg


class OverrideRulesTests(unittest.TestCase):
    def test_explicit_override_does_not_require_known_default(self):
        params = dict(W=dict(type='UInt', legalDomain=dict(type='integerRange', minimum='1', maximum='16'),
                             defaultValue=dict(type='unknown')))
        self.assertEqual(cfg.resolve(params)['status'], 'unknown')
        result = cfg.resolve(params, dict(W=8), profile='p', snapshot='s')
        self.assertEqual(result['status'], 'legal')
        self.assertEqual(result['parameters']['W'], dict(legalStatus='legal', source='profile_override', value=8))

    def test_override_still_obeys_domain_and_does_not_resolve_derived_policy(self):
        params = dict(W=dict(type='UInt', legalDomain=dict(type='integerRange', minimum='1', maximum='16'),
                             defaultValue=dict(type='unknown')))
        self.assertEqual(cfg.resolve(params, dict(W=17))['status'], 'illegal')
        params['W']['derivedExprRef'] = 'unresolved'
        self.assertEqual(cfg.resolve(params, dict(W=8))['status'], 'unknown')
