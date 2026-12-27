"""docs/44 9.4: /api/configuration-diff over the real fixture and HTTP; it never starts an elaboration itself."""
import json
import sys
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from integration.test_elaboration_impact_http import ElaborationImpactHttp


class ConfigurationDiffHttp(ElaborationImpactHttp):
    test_impact_needs_a_previous_elaboration_and_names_what_changed = None

    def diff(self, base, target):
        request = Request(self.base + f'/api/configuration-diff/{base}/{target}', headers={'X-SAEL-Session': self.state.token})
        with urlopen(request, timeout=60) as response:
            return json.loads(response.read())

    def test_unknown_until_elaborated_then_same_snapshot_has_no_difference(self):
        first = self.state.versions[0].snapshot_id
        self.assertEqual(self.diff(first, first)['status'], 'unknown')
        self.assertIsNone(getattr(self.state.versions[0], 'elaboration_result', None))
        self.elaborate(first)
        result = self.diff(first, first)
        self.assertEqual(result['status'], 'compared')
        self.assertEqual((result['parameters'], result['widths']), ([], []))
        self.assertTrue(result['obligations'] == [] or all(o['base'] == o['target'] for o in result['obligations']))

    def test_missing_snapshot_is_rejected(self):
        with self.assertRaises(HTTPError) as caught:
            self.diff('0' * 64, self.state.versions[0].snapshot_id)
        self.assertEqual(caught.exception.code, 409)


class ConfigurationDiffOpenApi(unittest.TestCase):
    def test_route_is_documented_with_error_responses_and_served(self):
        root = Path(__file__).resolve().parents[2]
        spec = json.loads((root / 'contracts/api/openapi.json').read_text(encoding='utf-8'))
        op = spec['paths']['/api/configuration-diff/{base}/{target}']['get']
        self.assertEqual({p['name'] for p in op['parameters']}, {'base', 'target'})
        self.assertTrue({'200', '400', '409'} <= set(op['responses']))
        body = op['responses']['200']['content']['application/json']['schema']
        self.assertEqual(body['properties']['status']['enum'], ['compared', 'unknown'])
        self.assertIn('/api/configuration-diff/', (root / 'src/sael/server/app.py').read_text(encoding='utf-8'))
        module = (root / 'viewer/features/contracts/configuration-contract.mjs').read_text(encoding='utf-8')
        self.assertIn('/api/configuration-diff/', module)


if __name__ == '__main__':
    unittest.main()
