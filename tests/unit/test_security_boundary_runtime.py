"""Runtime boundary regressions for docs/97."""
import json
from email.message import Message
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from sael.ai.providers import ResponsesAdapter
from sael.cli import main as cli
from sael.server import app
from sael.integration import security_confidentiality as security
from sael.source import model_loader
import serve


class SecurityRuntimeTests(unittest.TestCase):
    def test_new_project_and_default_launch_do_not_enable_external_delivery(self):
        with tempfile.TemporaryDirectory() as folder, patch('socket.socket.connect', side_effect=AssertionError('network used')):
            project = Path(folder) / 'new-project'
            result, code = cli.execute(cli.parse(['--project', str(project), 'init']))
            self.assertEqual(code, 0)
            self.assertTrue((project / 'sael.project.yaml').is_file())
            with patch.object(app, 'run') as launch:
                _, code = cli.execute(cli.parse(['--project', str(project), 'serve', '--no-open']))
                self.assertEqual(code, 0)
                self.assertIs(launch.call_args.kwargs['external_send_enabled'], False)
                cli.execute(cli.parse(['--project', str(project), 'serve', '--no-open', '--allow-external-send']))
                self.assertIs(launch.call_args.kwargs['external_send_enabled'], True)
            remote = ResponsesAdapter('REMOTE', 'model', 'https://example.com', 'KEY')
            with self.assertRaises(security.SendDenied):
                remote._guard_send(['ART-RTL'], 'source', {'input':'source', 'store':False})

    def test_request_framing_rejects_ambiguous_and_unbounded_bodies(self):
        headers = Message()
        headers['Content-Type'] = 'application/json'
        headers['Content-Length'] = '7'
        self.assertEqual(security.request_content_length(headers, 10), 7)
        with self.assertRaises(ValueError):
            security.request_content_length(headers, 6)
        headers['Content-Length'] = '7'
        with self.assertRaises(ValueError):
            security.request_content_length(headers, 10)
        del headers['Content-Length']
        headers['Content-Length'] = '7'
        headers['Transfer-Encoding'] = 'chunked'
        with self.assertRaises(ValueError):
            security.request_content_length(headers, 10)

    def test_export_redacts_structured_fields_without_breaking_json(self):
        payload = {'apiKey': 'private "quoted" value', 'nested': {'sessionId': 'secret'},
                   'text': 'normal source', 'value': 'token-123'}
        result = json.loads(serve.redacted_export(payload, 'token-123'))
        self.assertEqual(result['apiKey'], security.REDACTED)
        self.assertEqual(result['nested']['sessionId'], security.REDACTED)
        self.assertEqual(result['text'], 'normal source')
        self.assertNotIn('token-123', result['value'])

    def test_credentials_in_encoded_urls_are_rejected(self):
        self.assertTrue(security.sensitive_url('/api/v1/x?%74oken=abc'))
        self.assertTrue(security.sensitive_url('/api/v1/x?q=private-token', 'private-token'))
        self.assertFalse(security.sensitive_url('/api/v1/x?search=normal&offset=1', 'private-token'))

    def test_project_reads_use_checked_handle_and_reject_links(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            path = root / 'record.json'
            path.write_text('{"kind":"Review"}', encoding='utf8')
            with patch.object(security, 'open_checked', wraps=security.open_checked) as opened:
                self.assertEqual(model_loader.read_object(path, root=root)['kind'], 'Review')
                opened.assert_called_once()
            with self.assertRaises(ValueError):
                model_loader.safe_path(root, 'nested/NUL/file')
            self.assertEqual(model_loader.safe_path(root / 'new', 'file.json'), root / 'new' / 'file.json')

    def test_provider_cannot_send_without_live_permission_or_local_endpoint(self):
        payload = {'input': 'untrusted source', 'store': False}
        remote = ResponsesAdapter('REMOTE', 'model', 'https://example.com', 'KEY')
        with self.assertRaises(security.SendDenied):
            remote._guard_send(['A'], 'body', payload)
        mislabeled = ResponsesAdapter('LOCAL', 'model', 'https://example.com', 'KEY', is_local=True)
        with self.assertRaises(security.SendDenied):
            mislabeled._guard_send(['A'], 'body', payload)


if __name__ == '__main__':
    unittest.main()
