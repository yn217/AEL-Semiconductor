import sys
import unittest
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from providers import _NoProviderRedirect


class RedirectTest(unittest.TestCase):
    def test_redirects_are_rejected_before_following(self):
        handler = _NoProviderRedirect()
        request = urllib.request.Request('https://example.test/start', data=b'private',
                                         headers={'Authorization': 'Bearer test'})
        for code in (301, 302, 303, 307, 308):
            with self.subTest(code=code), self.assertRaisesRegex(RuntimeError, 'redirected'):
                handler.redirect_request(request, None, code, 'redirect', {}, 'https://other.test/')
