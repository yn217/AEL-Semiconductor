import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import tempfile
import unittest
from pathlib import Path

from sael.integration import security_confidentiality as security
from sael.integration.trust_authorization import authorize


class TrustAuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name) / 'project'
        self.dependency = Path(self.tmp.name) / 'dependency'
        self.project.mkdir()
        self.dependency.mkdir()
        T = security.TrustBoundary
        self.boundaries = [T('p', (str(self.project),), ('read', 'write'), 'none', 'local', 'project_root'),
                           T('d', (str(self.dependency),), ('read',), 'none', 'local', 'dependency_root'),
                           T('c', (), ('read',), 'loopback', 'local', 'core_api'),
                           T('b', (), ('read',), 'loopback', 'local', 'browser'),
                           T('e', (), ('send',), 'loopback', 'local', 'external_provider')]
        self.policy = security.AccessPolicy('local-session', ('A',), ('sidecar',))

    def check(self, zone='project_root', operation='read', **kw):
        args = dict(session_ref='opaque-ref', session_scope='local-session', classification='local',
                    classification_rules={'local': lambda level, op: security.Decision(
                        security.ALLOW if level == 'local' else security.DENY, 'classification checked')})
        args.update(kw)
        return authorize(self.boundaries, zone, self.policy, operation, **args)

    def test_path_artifact_and_audit(self):
        result = self.check(path=self.project / 'private.sv', artifact_id='A')
        self.assertEqual(result['decision'].decision, security.ALLOW)
        self.assertFalse(result['identityVerified'])
        self.assertEqual(result['audit'].actorOrSessionRef, 'opaque-ref')
        self.assertNotIn('private.sv', repr(result['audit']))
        self.assertTrue(result['audit'].scopeDigest.startswith('sha256:'))
        self.assertEqual(self.check(path='rtl/a.sv')['decision'].decision, security.ALLOW)
        self.assertEqual(self.check(path='../outside')['decision'].decision, security.DENY)
        self.assertEqual(self.check(path=self.dependency / 'x')['decision'].decision, security.DENY)
        self.assertEqual(self.check(artifact_id='other')['decision'].decision, security.DENY)

    def test_write_requires_explicit_kind_and_scope(self):
        self.assertEqual(self.check(operation='write')['decision'].decision, security.UNKNOWN)
        self.assertEqual(self.check(operation='write', write_kind='sidecar')['decision'].decision, security.ALLOW)
        self.assertEqual(self.check(operation='write', write_kind='rtl')['decision'].decision, security.DENY)
        self.assertEqual(self.check(session_scope='other')['decision'].decision, security.UNKNOWN)
        self.assertEqual(self.check(deployment='lan')['decision'].decision, security.DENY)

    def test_missing_policy_and_unrecognized_classification_are_not_allowed(self):
        for args in (dict(classification=None), dict(classification_rules={}), dict(session_ref='')):
            self.assertEqual(self.check(**args)['decision'].decision, security.UNKNOWN)
        self.assertEqual(self.check(classification='restricted')['decision'].decision, security.DENY)
        self.assertEqual(self.check(classification_rules={'local': lambda *_: True})['decision'].decision, security.UNKNOWN)

    def test_loopback_requires_consent_for_provider_and_rejects_remote(self):
        self.assertEqual(self.check('external_provider', 'send')['decision'].decision, security.UNKNOWN)
        self.assertEqual(self.check('external_provider', 'send', destination='http://localhost:123')['decision'].decision,
                         security.DENY)
        self.policy = security.AccessPolicy('local-session', ('A',), ('sidecar',), externalConsentRef='consent')
        for url, expected in [('http://127.0.0.1:123', security.ALLOW), ('http://[::1]:123', security.ALLOW),
                              ('https://example.com', security.DENY), ('http://localhost.evil', security.DENY),
                              ('http://user@localhost', security.DENY)]:
            with self.subTest(url=url):
                self.assertEqual(self.check('external_provider', 'send', destination=url)['decision'].decision, expected)

    def test_overlapping_roots_and_unknown_zones_do_not_grant(self):
        self.boundaries[1] = security.TrustBoundary('d', (str(self.project / 'nested'),), ('read',),
                                                    'none', 'local', 'dependency_root')
        self.assertEqual(self.check()['decision'].decision, security.UNKNOWN)
        self.boundaries.pop(1)
        self.assertEqual(self.check('unknown')['decision'].decision, security.UNKNOWN)


if __name__ == '__main__':
    unittest.main()
