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

API = json.loads((Path(__file__).resolve().parents[1] / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))

UNSCHEMATIZED = set()  # every operation with a documented success response now has a schema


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
    """The schema of the first documented success response, including binary downloads."""
    for code in ('200', '201', '202'):
        if code in operation['responses']:
            content = operation['responses'][code].get('content', {})
            if 'application/json' in content:
                return content['application/json'].get('schema')
            for mime in ('application/pdf', 'text/csv'):
                schema = content.get(mime, {}).get('schema', {})
                if schema.get('type') == 'string' and (schema.get('format') == 'binary' or mime == 'text/csv'):
                    return schema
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


class ErrorResponseSchemas(unittest.TestCase):
    """Every documented 4xx/5xx response carries the shared Error body, except the listed bare-state replies.

    Handler.error() produces the Error body, but not every error-status reply: selection-page answers 429 with a bare
    {state}, and the stock BaseHTTPRequestHandler sends HTML for 414/431/501, which are undocumented here."""

    BARE_STATE = {'GET /api/browse/{snapshot}/selection-page 429': 'busy'}

    @staticmethod
    def error_responses():
        for path, methods in API['paths'].items():
            for method, operation in methods.items():
                if method not in METHODS:
                    continue
                for code, response in operation.get('responses', {}).items():
                    if code[0] in '45':
                        yield f'{method.upper()} {path} {code}', response

    def test_every_error_response_documents_the_error_body(self):
        missing = [name for name, response in self.error_responses()
                   if name not in self.BARE_STATE and response.get('content', {}).get('application/json', {}).get('schema')
                   != {'$ref': '#/components/schemas/Error'}]
        self.assertEqual(missing, [])

    def test_bare_state_replies_are_documented_as_such(self):
        found = dict(self.error_responses())
        for name, state in self.BARE_STATE.items():
            schema = found[name]['content']['application/json']['schema']
            self.assertEqual(schema['properties']['state'], {'const': state}, name)

    def test_there_are_error_responses_to_check(self):
        self.assertGreater(len(list(self.error_responses())), 300)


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
