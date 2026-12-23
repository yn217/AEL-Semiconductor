import ast
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))


def body_schema(path, method='post'):
    return API['paths'][path][method]['requestBody']['content']['application/json']['schema']


class ReviewRouteContract(unittest.TestCase):
    def test_gap_review_post_matches_submit_validation(self):
        source = (ROOT / 'gap_workbench.py').read_text(encoding='utf8')
        submit = source[source.index('def submit('):]
        required = set(ast.literal_eval(re.search(r'required = (\{.*?\})', submit, re.S).group(1)))
        actions = set(ast.literal_eval(re.search(r"body\['action'\] not in (\(.*?\))\)", submit, re.S).group(1)))
        schema = body_schema('/api/v1/gap-review')
        self.assertEqual(set(schema['required']), required)
        self.assertEqual(set(schema['properties']), required | {'expectedCurrentDigest'})
        self.assertEqual(set(schema['properties']['action']['enum']), actions)
        self.assertIs(schema['additionalProperties'], False)
        self.assertEqual(schema['properties']['confirmedByUser'], {'const': True})

    def test_artifact_refresh_post_matches_handler_keys(self):
        serve = (ROOT / 'src/sael/server/app.py').read_text(encoding='utf8')
        required = set(ast.literal_eval(re.search(r'required = (\{"snapshotId", "artifactId", "reason"\})', serve).group(1)))
        schema = body_schema('/api/v1/artifact-refresh')
        self.assertEqual(set(schema['required']), required)
        self.assertEqual(set(schema['properties']), required | {'planDigest'})
        self.assertIs(schema['additionalProperties'], False)

    def test_mutating_routes_require_the_confirm_header_and_document_403(self):
        for path in ('/api/v1/artifact-refresh', '/api/v1/gap-review'):
            operation = API['paths'][path]['post']
            header = [p for p in operation['parameters'] if p['name'] == 'X-SAEL-Confirm']
            self.assertEqual(len(header), 1, path)
            self.assertTrue(header[0]['required'])
            self.assertIn('403', operation['responses'])

    def test_post_status_codes_match_the_exception_mapping_in_serve(self):
        serve = (ROOT / 'src/sael/server/app.py').read_text(encoding='utf8')
        tail = serve[serve.index('except PermissionError as exc:'):]
        mapping = dict(re.findall(r'except \(?([\w., ]+?)\)?(?: as \w+)?:\s*\n\s*self\.error\((\d+),', tail))
        self.assertEqual(mapping.get('PermissionError'), '403')
        self.assertEqual(mapping.get('sqlite3.Error'), '503')
        self.assertEqual(mapping.get('RuntimeError'), '429')
        self.assertEqual(mapping.get('ValueError, TypeError, KeyError'), '422')
        self.assertEqual(mapping.get('Changed, reviews.Conflict, OSError'), '409')
        for path in ('/api/v1/artifact-refresh', '/api/v1/gap-review'):
            self.assertEqual(set(API['paths'][path]['post']['responses']),
                             {'200', '400', '403', '409', '422', '429', '503'}, path)

    def test_artifact_refresh_reason_limit_matches_plan(self):
        source = (ROOT / 'artifact_refresh.py').read_text(encoding='utf8')
        limit = int(re.search(r'len\(reason\) > (\d+)', source).group(1))
        schema = body_schema('/api/v1/artifact-refresh')
        self.assertEqual(schema['properties']['reason']['maxLength'], limit)

    def test_gap_review_get_documents_context_errors(self):
        operation = API['paths']['/api/v1/gap-review']['get']
        self.assertEqual({p['name'] for p in operation['parameters']}, {'snapshot', 'gap'})
        self.assertTrue({'200', '400', '409'} <= set(operation['responses']))


if __name__ == '__main__':
    unittest.main()
