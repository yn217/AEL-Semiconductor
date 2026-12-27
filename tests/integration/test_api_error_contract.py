"""#115: cursor rejection, 409 conflicts and the {code,message,diagnosticId,retryable,details} error body."""
import json
import sys
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from api_read import View
from model_loader import load

CONTRACT = json.loads((ROOT / 'contracts/api/openapi.json').read_text('utf8'))
ERROR = Draft202012Validator(dict(CONTRACT['components']['schemas']['Error'], components=CONTRACT['components']))


class ApiErrorContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = load(ROOT / 'examples/sync_fifo')
        cls.view = View(cls.model)

    def call(self, route, **params):
        params.setdefault('profile', self.model.profile)
        if route != 'snapshots/current':
            params.setdefault('snapshot', self.view.snapshot)
        return self.view.get('/api/v1/' + route, params)

    def rejected(self, status, route, **params):
        code, body = self.call(route, **params)
        self.assertEqual(code, status, body)
        ERROR.validate(body)
        self.assertEqual(body['code'], f'HTTP_{status}')
        self.assertEqual(body['retryable'], status == 409)
        return body

    def test_snapshot_and_profile_conflicts_are_retryable_409(self):
        self.rejected(409, 'patterns', snapshot='0' * 64)
        self.rejected(409, 'patterns', profile='no-such-profile')
        self.rejected(409, 'snapshots/current', profile='no-such-profile')

    def test_missing_or_invalid_query_is_a_non_retryable_400(self):
        self.rejected(400, 'patterns', limit='0x10')
        self.rejected(400, 'patterns', limit='501')
        self.rejected(400, 'patterns', profile='')
        self.rejected(400, 'patterns', unknown='\x00')
        self.rejected(404, 'entities/NO-SUCH-RECORD')

    def test_snapshot_is_required_on_every_route_except_current(self):
        code, body = self.view.get('/api/v1/patterns', {'profile': self.model.profile})
        self.assertEqual(code, 400, body)
        ERROR.validate(body)
        self.assertEqual(self.view.get('/api/v1/snapshots/current', {'profile': self.model.profile})[0], 200)

    def test_cursor_is_bound_to_route_filters_signature_and_offset(self):
        first = self.call('patterns', limit='1')[1]
        cursor = first['nextCursor']
        self.assertEqual(self.call('patterns', limit='1', cursor=cursor)[0], 200)
        offset, _, signature = cursor.partition('.')
        flipped = signature[:-1] + ('0' if signature[-1] != '0' else '1')
        for label, bad in {
            'tampered signature': f'{offset}.{flipped}',
            'forged offset': f'{int(offset) + 1}.{signature}',
            'no signature': offset,
            'empty signature': offset + '.',
            'not a number': 'x.' + signature,
            'negative offset': '-1.' + signature,
            'non-ascii': offset + '.' + signature + '\u00e9',
        }.items():
            with self.subTest(label):
                self.rejected(400, 'patterns', limit='1', cursor=bad)
        with self.subTest('different filter'):
            self.rejected(400, 'patterns', limit='1', cursor=cursor, requirement='REQ-FIFO-002')
        with self.subTest('different limit (implementation-specific: docs/20 binds snapshot+filter+sort, not limit)'):
            self.rejected(400, 'patterns', limit='2', cursor=cursor)
        with self.subTest('other route'):
            self.rejected(400, 'matrix', limit='1', cursor=cursor)

    def test_cursor_is_bound_to_the_issuing_process_key(self):
        # Both Views load the same fixture and share a snapshot id; only the random HMAC key differs. This does
        # not test cross-snapshot binding (a different snapshot id is refused earlier with 409).
        cursor = self.call('patterns', limit='1')[1]['nextCursor']
        other = View(load(ROOT / 'examples/sync_fifo'))
        params = dict(profile=self.model.profile, snapshot=other.snapshot, limit='1', cursor=cursor)
        code, body = other.get('/api/v1/patterns', params)
        self.assertEqual(code, 400, body)
        ERROR.validate(body)


if __name__ == '__main__':
    unittest.main()
