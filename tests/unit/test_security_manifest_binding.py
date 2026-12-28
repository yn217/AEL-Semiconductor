import unittest

from sael.ai.providers import ResponsesAdapter
from sael.integration.security_confidentiality import SendDenied, export_preview, parse_policy, sensitive_url


class SecurityManifestBindingTest(unittest.TestCase):
    def test_remote_cannot_bypass_policy_with_optional_guard(self):
        adapter = ResponsesAdapter('remote', 'model', 'https://example.invalid', 'KEY',
                                   ai_policy_external_send_enabled=True)
        with self.assertRaises(SendDenied):
            adapter._guard_send(['A'], 'body', {'input': 'body'})

    def test_manifest_must_cover_exact_actual_artifacts_and_payload(self):
        policy = parse_policy(dict(id='P', allowedProviderIds=['local'], allowedArtifactIds=['A', 'B'],
                                   allowedClassification=['internal'], allowExternal=False,
                                   expiresAt='2099-01-01T00:00:00Z', approvalRef='review'))
        adapter = ResponsesAdapter('local', 'model', 'http://127.0.0.1:1234', 'KEY', is_local=True,
                                   send_policy=policy)
        manifest = [dict(artifactId='A', classification='internal')]
        self.assertEqual(adapter._guard_send(['A'], 'body', {'input': 'body'}, required=True, manifest=manifest),
                         {'input': 'body'})
        for ids, body, payload, records in ((['A', 'B'], 'body', {'input': 'body'}, manifest),
                                            (['A'], 'body', {'input': 'other'}, manifest),
                                            (['A'], 'body', {'input': 'body'}, manifest * 2)):
            with self.assertRaises(SendDenied):
                adapter._guard_send(ids, body, payload, required=True, manifest=records)

    def test_nested_url_credentials_and_structured_preview(self):
        for url in ('/api?%2574oken=value', '/api%3Fsession%3Dsecret', 'http://user:pass@localhost/api'):
            self.assertTrue(sensitive_url(url))
        self.assertFalse(sensitive_url('/api?search=abc'))
        preview = export_preview(iter([{'sessionId': 'private-value'}, 'normal']))
        self.assertNotIn('private-value', str(preview))
        self.assertEqual(preview['redactedLineCount'], 1)
