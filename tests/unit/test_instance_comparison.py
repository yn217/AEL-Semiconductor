import unittest

from sael.core.instance_comparison import definition_index, definition_instances


class InstanceComparisonTests(unittest.TestCase):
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
