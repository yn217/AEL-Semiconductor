import unittest

from sael.core.document_structure import check_coverage


class CoverageRanges(unittest.TestCase):
    def test_overlap_and_out_of_bounds_are_reported_without_expanding(self):
        def element(identifier, first, last):
            return dict(localId=identifier, kind='PARAGRAPH', parentLocalId=None,
                        locator=dict(startLine=first, endLine=last))
        manifest = dict(format='markdown', elements=[element('a', 1, 2), element('b', 2, 2),
                                                     element('bad', 1, 10**12)])
        result = check_coverage(manifest, 'one\ntwo\nthree\n')
        self.assertEqual(result['uncoveredLines'], [3])
        self.assertEqual(result['multiplyCoveredLines'], [2])
        self.assertEqual(result['invalidLineRanges'], ['bad'])
