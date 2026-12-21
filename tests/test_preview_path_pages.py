import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_preview import path_page


class PreviewPathPages(unittest.TestCase):
    def test_large_directory_batches_reach_last_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            directory = root / 'specs'
            directory.mkdir()
            for i in range(2050):
                (directory / f'{i:05}.txt').touch()
            (directory / 'zz.md').touch()
            model = SimpleNamespace(root=root, config={'roots': {'specs': ['specs']}}, ignored=lambda path: False)
            with patch('source_preview.Model', return_value=model):
                result = path_page(root, query='zz', budget=20000)
                self.assertEqual(result['items'], ['specs/zz.md'])
                self.assertIsNone(result['nextCursor'])

    def test_resume_bounded_scan_and_bind_cursor(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for name in ('a/one.md', 'a/two.md', 'b/three.md', 'b/four.sv', 'z/five.md'):
                path = root / 'specs' / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('text', encoding='utf8')
            model = SimpleNamespace(root=root, config={'roots': {'specs': ['specs', 'specs/a'], 'rtl': ['specs']}},
                                    ignored=lambda path: False)
            with patch('source_preview.Model', return_value=model):
                cursor, found, pages = None, [], 0
                while True:
                    page = path_page(root, query='md', cursor=cursor, limit=2, budget=2)
                    found.extend(page['items'])
                    pages += 1
                    cursor = page['nextCursor']
                    if cursor is None:
                        break
                    with self.assertRaises(ValueError):
                        path_page(root, query='different', cursor=cursor)
                    with self.assertRaises(ValueError):
                        path_page(root, kind='rtl', query='md', cursor=cursor)
                    self.assertLess(pages, 20)
                self.assertEqual(found, ['specs/a/one.md', 'specs/a/two.md', 'specs/b/three.md', 'specs/z/five.md'])
                self.assertGreater(pages, 2)
                with self.assertRaises(ValueError):
                    path_page(root, cursor='not-a-cursor')


if __name__ == '__main__':
    unittest.main()
