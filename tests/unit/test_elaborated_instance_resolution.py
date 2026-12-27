import unittest

import elaborated_design as design


class InstanceResolutionTests(unittest.TestCase):
    def test_resolved_binding_requires_type_and_non_null_value(self):
        base = dict(parameterRef='P', source='default', typeRef='int', resolution='resolved', value=0)
        self.assertEqual(design.parameter_binding(base)[0]['value'], 0)
        for changed in (dict(typeRef=None), dict(typeRef=' '), dict(value=None), dict(source=None)):
            binding, diagnostic = design.parameter_binding(dict(base, **changed))
            self.assertEqual(binding['resolution'], 'unknown')
            self.assertNotIn('value', binding)
            self.assertIsNotNone(diagnostic)

    def test_width_requires_frontend_resolved_positive_integer(self):
        instance = dict(pathSegments=[dict(kind='instance', name='u')], definitionRef='def', active=True)
        for value in (None, False, 0, -1, '8'):
            result = design.normalize([dict(instance, width=dict(resolved=value, expression='W'))])
            self.assertEqual(result['instances'][0]['width'], dict(resolved=None, expression='W'))
            self.assertIn('width-unresolved', [d['code'] for d in result['diagnostics']])
        result = design.normalize([dict(instance, width=dict(resolved=8, expression='W'))])
        self.assertEqual(result['instances'][0]['width'], dict(resolved=8, expression='W'))
