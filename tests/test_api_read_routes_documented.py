"""#115: every read route served by api_read.py is documented in api/openapi.json (implementation -> contract).

test_openapi_routes_served checks the other direction (documented -> served)."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))
SOURCE = (ROOT / 'src' / 'sael' / 'server' / 'api_read.py').read_text(encoding='utf8')


def served_routes():
    names = set(re.findall(r'\broute == "([a-z0-9-]+)"', SOURCE))
    for group in re.findall(r'\broute in \(([^)]*)\)', SOURCE):
        names.update(re.findall(r'"([a-z0-9-]+)"', group))
    return names


class ApiReadRoutesDocumented(unittest.TestCase):
    def test_every_route_branch_has_a_get_operation(self):
        routes = served_routes()
        self.assertGreater(len(routes), 10, routes)                     # the scan itself must keep working
        for name in sorted(routes):
            documented = [path for path, item in API['paths'].items()
                          if 'get' in item and (path == f'/api/v1/{name}' or path.startswith(f'/api/v1/{name}/'))]
            with self.subTest(route=name):
                self.assertTrue(documented, f'api_read route "{name}" has no GET operation in api/openapi.json')

    def test_the_scan_notices_an_undocumented_route(self):
        self.assertIn('source-inventory', served_routes())
        self.assertIn('verification-plan', served_routes())


if __name__ == '__main__':
    unittest.main()
