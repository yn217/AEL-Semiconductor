"""#115 ratchet: every documented operation needs an informative JSON schema on its success response (200, else 201/202).

"Informative" means properties/required, items, a composition keyword, enum/const or a scalar type after
resolving $ref; a bare {type: object}, {}, additionalProperties alone, a description only, an unresolvable $ref
or an array without informative items is not.

Operations listed in UNSCHEMATIZED are known gaps (their response shape cannot be checked yet). The list may
only shrink: adding a new operation without a schema, or giving a listed one a schema without removing it
here, fails. Do not add entries to make this pass; write the schema."""
import json
import unittest
from pathlib import Path

API = json.loads((Path(__file__).resolve().parents[1] / 'api' / 'openapi.json').read_text(encoding='utf8'))

UNSCHEMATIZED = {
    'GET /api/browse/{snapshot}/anchor-page',
    'GET /api/browse/{snapshot}/anchor/{anchor}',
    'GET /api/browse/{snapshot}/impact-anchor/{requirement}',
    'GET /api/browse/{snapshot}/impact-ranges/{requirement}',
    'GET /api/browse/{snapshot}/impact-reasons/{requirement}',
    'GET /api/browse/{snapshot}/impact/{requirement}',
    'GET /api/browse/{snapshot}/source-map',
    'GET /api/browse/{snapshot}/verification-ranges/{requirement}',
    'GET /api/browse/{snapshot}/verification/{requirement}',
    'GET /api/v1/diagram/{snapshotId}/{artifactId}',
    'GET /api/v1/eda-diagnostics/{snapshotId}',
    'GET /api/v1/eda/{snapshotId}',
    'GET /api/v1/global-source-search',
    'GET /api/v1/index/jobs/{jobId}',
    'GET /api/v1/markdown-context',
    'GET /api/v1/pattern-diff',
    'GET /api/v1/rtl-candidates',
    'GET /api/v1/rtl-structure-diff',
    'GET /api/v1/sdc/{snapshotId}/{artifactId}',
    'GET /api/v1/source-columns',
    'GET /api/v1/source-preview',
    'GET /api/v1/source-search',
    'GET /api/v1/spec-section-diff',
    'GET /api/v1/sv-context',
    'GET /api/v1/sv-definition',
    'GET /api/v1/sva/{snapshotId}/{artifactId}',
    'GET /api/v1/tasks/rtl/plan-jobs/{jobId}',
    'GET /api/v1/tasks/rtl/plans/{taskId}',
    'GET /api/v1/uvm/{snapshotId}/{artifactId}',
    'GET /api/v1/waveform/{snapshotId}/{artifactId}',
    'POST /api/v1/ai-answer-preview',
    'POST /api/v1/ai-question-preview',
    'POST /api/v1/index/cancel',
    'POST /api/v1/manual-requirements',
    'POST /api/v1/matrix/cancel',
    'POST /api/v1/review-export',
    'POST /api/v1/source-search/cancel',
    'POST /api/v1/spec-import',
    'POST /api/v1/tasks/checkpoints/execute',
    'POST /api/v1/tasks/checkpoints/save',
    'POST /api/v1/tasks/impacts/execute',
    'POST /api/v1/tasks/patterns/save',
    'POST /api/v1/tasks/requirements/save',
    'POST /api/v1/tasks/rtl/jobs/{jobId}/cancel',
    'POST /api/v1/tasks/rtl/jobs/{jobId}/resume',
    'POST /api/v1/tasks/rtl/plan-jobs',
    'POST /api/v1/tasks/rtl/plan-jobs/{jobId}/cancel',
    'POST /api/v1/waveform/cancel',
}


METHODS = ('get', 'post', 'put', 'patch', 'delete')


def resolve(schema, seen=()):
    """Follow $ref chains; an unresolvable or cyclic reference is no schema."""
    while isinstance(schema, dict) and '$ref' in schema:
        ref = schema['$ref']
        if ref in seen or not ref.startswith('#/'):
            return None
        seen += (ref,)
        node = API
        for part in ref[2:].split('/'):
            node = node.get(part) if isinstance(node, dict) else None
        schema = node
    return schema


def informative(schema):
    schema = resolve(schema)
    if not isinstance(schema, dict):
        return False
    if any(k in schema for k in ('oneOf', 'anyOf', 'allOf', 'enum', 'const')):
        return True
    kind = schema.get('type')
    if kind == 'object':
        return bool(schema.get('properties') or schema.get('required'))
    if kind == 'array':
        return informative(schema.get('items'))
    return kind in ('string', 'integer', 'number', 'boolean')


def success_schema(operation):
    """The JSON schema of the first documented success response (200, 201 or 202), else None."""
    for code in ('200', '201', '202'):
        if code in operation['responses']:
            return operation['responses'][code].get('content', {}).get('application/json', {}).get('schema')
    return None


def schemaless():
    return {f'{method.upper()} {path}' for path, methods in API['paths'].items()
            for method, operation in methods.items()
            if method in METHODS and not informative(success_schema(operation))}


class ResponseSchemaRatchet(unittest.TestCase):
    def test_no_new_operation_without_a_response_schema(self):
        self.assertEqual(sorted(schemaless() - UNSCHEMATIZED), [])

    def test_listed_operations_are_removed_once_they_have_a_schema(self):
        self.assertEqual(sorted(UNSCHEMATIZED - schemaless()), [])

    def test_listed_operations_exist(self):
        existing = {f'{m.upper()} {p}' for p, ms in API['paths'].items() for m in ms}
        self.assertEqual(sorted(UNSCHEMATIZED - existing), [])


class InformativeJudgement(unittest.TestCase):
    """The ratchet's own criterion, on synthetic schemas, so loose shapes cannot slip through as 'real'."""

    def test_loose_shapes_are_not_informative(self):
        for schema in ({}, {'type': 'object'}, {'type': 'object', 'additionalProperties': True},
                       {'description': 'only text'}, {'type': 'array'}, {'type': 'array', 'items': {'type': 'object'}},
                       {'$ref': '#/components/schemas/NoSuchSchema'}, None):
            with self.subTest(schema=schema):
                self.assertFalse(informative(schema))

    def test_real_shapes_are_informative(self):
        for schema in ({'type': 'object', 'properties': {'a': {'type': 'string'}}},
                       {'type': 'object', 'required': ['a']},
                       {'type': 'array', 'items': {'type': 'object', 'properties': {'a': {}}}},
                       {'oneOf': [{'type': 'string'}]}, {'type': 'string'}, {'$ref': '#/components/schemas/Error'}):
            with self.subTest(schema=schema):
                self.assertTrue(informative(schema))

    def test_success_code_falls_back_to_202_and_other_methods_are_covered(self):
        body = {'content': {'application/json': {'schema': {'type': 'object', 'required': ['id']}}}}
        self.assertIsNotNone(success_schema({'responses': {'202': body}}))
        self.assertIsNone(success_schema({'responses': {'409': body}}))
        self.assertIn('delete', METHODS)
        self.assertIn('put', METHODS)


if __name__ == '__main__':
    unittest.main()
