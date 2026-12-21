import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import spec_review_queue as queue


class SpecReviewQueueTests(unittest.TestCase):
    def test_sections_ignore_fenced_headings_and_normalize_newlines(self):
        raw = b'# Top\r\ntext\r\n```md\r\n## example\r\n```\r\n## Child\r\nbody\r\n'
        sections = queue.sections(raw)
        self.assertEqual([s['path'] for s in sections], [('Top',), ('Top', 'Child')])
        self.assertEqual([(s['startLine'], s['endLine']) for s in sections], [(1, 5), (6, 7)])
        self.assertEqual(sections, queue.sections(raw.replace(b'\r\n', b'\n')))

    def test_changed_added_removed_and_duplicate_sections(self):
        old = queue.sections(b'# A\nold\n## B\nkeep\n## C\nremoved\n')
        new = queue.sections(b'# A\nnew\n## B\nkeep\n## D\nadded\n')
        changes = queue.compare_sections(old, new)
        self.assertEqual([c['state'] for c in changes], ['changed', 'added', 'removed'])
        self.assertEqual(changes[0]['before']['startLine'], 1)
        duplicate = queue.sections(b'# A\n## B\none\n## B\ntwo\n')
        self.assertEqual([c['state'] for c in queue.compare_sections(old, duplicate)],
                         ['changed', 'ambiguous', 'ambiguous', 'removed'])

    def test_scope_and_invalid_inventory(self):
        self.assertTrue(queue.in_scope('docs/13-sv-ingestion-contract.md'))
        self.assertFalse(queue.in_scope('viewer/app.js'))
        with self.assertRaises(ValueError):
            queue.report({'entries': [{'path': '../outside', 'blob': 'bad'}]})


if __name__ == '__main__':
    unittest.main()
