import unittest

from sael.core.instance_comparison import definition_index, definition_instances, instance_identity


class InstanceComparisonTests(unittest.TestCase):
    def test_structured_selection_distinguishes_equal_display_paths(self):
        paths = [[dict(kind='instance', name='top'), dict(kind='instance', name='a.b')],
                 [dict(kind='instance', name='top'), dict(kind='instance', name='a'),
                  dict(kind='instance', name='b')]]
        rows = [dict(path='top.a.b', pathSegments=p, definitionRef='A#leaf', ports=[]) for p in paths]
        result = dict(status='elaborated', items=rows)
        index = definition_index(result)
        self.assertFalse(definition_instances(result, 'A#leaf', selected='top.a.b', index=index)['selectionFound'])
        page = definition_instances(result, 'A#leaf', limit=1, selected_id=instance_identity(paths[1]), index=index)
        self.assertEqual((page['selectionFound'], page['offset']), (True, 1))
        self.assertEqual(page['items'][0]['instanceId'], instance_identity(paths[1]))

    def test_definition_filter_pagination_and_unknown_width(self):
        rows = [dict(path=f'top.u{i}', definitionRef='A#leaf' if i != 2 else 'B#leaf',
                     parameters={'WIDTH': str(i)}, ports=[dict(name='a', width={'resolved': i if i else None})],
                     portCount=2 if i == 0 else 1) for i in range(5)]
        result = dict(status='elaborated', items=rows, truncated=True)
        first = definition_instances(result, 'A#leaf', limit=2)
        second = definition_instances(result, 'A#leaf', offset=first['nextOffset'], limit=2)
        self.assertEqual((first['total'], first['nextOffset'], second['nextOffset']), (4, 2, None))
        self.assertEqual([r['path'] for r in first['items'] + second['items']],
                         ['top.u0', 'top.u1', 'top.u3', 'top.u4'])
        self.assertIsNone(first['items'][0]['ports'][0]['width'])
        self.assertTrue(first['items'][0]['portsTruncated'])
        self.assertTrue(first['partial'])
        index = definition_index(result)
        self.assertEqual(first, definition_instances(result, 'A#leaf', limit=2, index=index))
        self.assertEqual(second, definition_instances(result, 'A#leaf', offset=2, limit=2, index=index))

    def test_invalid_request(self):
        for definition, offset, limit in [('', 0, 1), ('x', -1, 1), ('x', 0, 51)]:
            with self.assertRaises(ValueError):
                definition_instances({}, definition, offset, limit)

    def test_selected_instance_opens_its_own_page(self):
        rows = [dict(path=f'top.u{i}', definitionRef='A#leaf', parameters={'WIDTH': '16' if i == 10 else '8'},
                     ports=[dict(name='a', width=dict(resolved=16 if i == 10 else 8))]) for i in range(12)]
        result = dict(status='elaborated', items=rows)
        page = definition_instances(result, 'A#leaf', limit=8, selected='top.u10')
        self.assertTrue(page['selectionFound'])
        self.assertEqual(page['offset'], 8)
        self.assertIn('top.u10', [r['path'] for r in page['items']])
        self.assertEqual(next(r for r in page['items'] if r['path'] == 'top.u10')['ports'][0]['width'], 16)
        self.assertFalse(definition_instances(result, 'A#leaf', limit=8, selected='top.missing')['selectionFound'])
        with self.assertRaises(ValueError):
            definition_instances(result, 'A#leaf', selected='')
