import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from interaction_preview import resource_relation_window


class ResourceRelationWindowTest(unittest.TestCase):
    def test_same_chain_includes_distinct_evidence_without_unrelated_edges(self):
        relations = [dict(leftLabel='a', rightLabel='alias', kind='same'),
                     dict(leftLabel='alias', rightLabel='b', kind='distinct'),
                     dict(leftLabel='x', rightLabel='y', kind='same')]
        index = {key: [i for i, r in enumerate(relations) if key in (r['leftLabel'], r['rightLabel'])]
                 for key in ('a', 'alias', 'b', 'x', 'y')}
        self.assertEqual(resource_relation_window(relations, index, {'a'}), relations[:2])
        self.assertEqual(resource_relation_window(relations, index, set()), [])


if __name__ == '__main__':
    unittest.main()
