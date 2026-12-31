import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from interaction_preview import _case_index


class ResourceWindowTests(unittest.TestCase):
    def test_coordinate_aliases_preserve_distinct_relations(self):
        case = dict(steps=[dict(id='S0', edge=0, domainRef='CLK')],
                    occurrences=[dict(id='A', stepRef='S0', resourceLabel='a'),
                                 dict(id='B', stepRef='S0', resourceLabel='b')],
                    expectations=[], relations=[],
                    resourceBindings=[dict(label=label, resourceRef='line', coordinates=dict(index=index))
                                      for label, index in [('a', 1), ('alias', 1), ('b', 2)]],
                    resourceRelations=[dict(leftLabel='alias', rightLabel='b', kind='distinct')])
        *_, roots, distinct = _case_index(case)
        self.assertEqual(roots['a'], roots['alias'])
        self.assertIn(roots['b'], distinct[roots['a']])


if __name__ == '__main__':
    unittest.main()
