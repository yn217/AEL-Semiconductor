import unittest

from serve import ROOT, STATIC


class SourceSearchDeliveryTests(unittest.TestCase):
    def test_search_target_is_served_to_all_importers(self):
        self.assertIn('/source-search-target.mjs', STATIC)
        self.assertIn('/features/spec-rtl/source-search-target.mjs', STATIC)
        target = ROOT / 'viewer' / 'features/spec-rtl/source-search-target.mjs'
        self.assertTrue(target.is_file())
        for name, ref in (('app/app.js', '../features/spec-rtl/source-search-target.mjs'),
                          ('components/lazy-source-search.mjs', '../features/spec-rtl/source-search-target.mjs'),
                          ('features/spec-rtl/source-search.js', './source-search-target.mjs')):
            with self.subTest(importer=name):
                self.assertIn("'" + ref + "'", (ROOT / 'viewer' / name).read_text(encoding='utf8'))


if __name__ == '__main__':
    unittest.main()
