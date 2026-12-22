import unittest

from serve import ROOT, STATIC


class SourceSearchDeliveryTests(unittest.TestCase):
    def test_search_target_is_served_to_all_importers(self):
        self.assertIn('/source-search-target.mjs', STATIC)
        target = ROOT / 'viewer' / 'source-search-target.mjs'
        self.assertTrue(target.is_file())
        for name in ('app.js', 'lazy-source-search.mjs', 'source-search.js'):
            with self.subTest(importer=name):
                self.assertIn("'./source-search-target.mjs'", (ROOT / 'viewer' / name).read_text(encoding='utf8'))


if __name__ == '__main__':
    unittest.main()
