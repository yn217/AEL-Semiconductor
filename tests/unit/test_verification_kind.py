import sys
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from browse import BrowseIndex


class VerificationKindTest(unittest.TestCase):
    def test_summary_uses_earliest_approved_anchor_without_paint_index(self):
        rows = [dict(id='REQ-1', kind='Requirement', title='One', sourceAnchors=[]),
                dict(id='VP-1', kind='VerificationPattern', title='Case', profiles=[],
                     lifecycle='draft', requirements=['REQ-1']),
                dict(id='ART-SVA', kind='Artifact', artifactKind='sva', path='a.sv')]
        for line, state in ((30, 'approved'), (2, 'proposed'), (10, 'approved')):
            anchor = f'ANC-{line}'
            rows.extend([dict(id=anchor, kind='Anchor', valid=True, artifact='ART-SVA',
                              snapshot=dict(span=dict(startLine=line, endLine=line, startColumn=1, endColumn=4))),
                         dict(id=f'TR-{line}', kind='Trace', **{'from': {'id': 'VP-1'}, 'to': {'id': 'ART-SVA'}},
                              relation='observed_by', reviewState=state, anchors=[dict(anchorId=anchor)])])
        index = BrowseIndex(rows)
        class CountedLinks(list):
            scans = 0
            def __iter__(self):
                self.scans += 1
                return super().__iter__()
        links = CountedLinks(index.non_implementation_links['VP-1'])
        index.non_implementation_links['VP-1'] = links
        with patch.object(index, 'prepare_ranges', side_effect=AssertionError('unexpected paint index')):
            page = index.verification_page('REQ-1', 'sva')
            index.verification_page('REQ-1', 'sva')
        self.assertEqual(links.scans, 1)
        self.assertEqual(page['activeCount'], 3)
        self.assertEqual(page['active'][0]['id'], 'ANC-30')
        self.assertEqual(page['followCount'], 2)
        self.assertEqual(page['followActive'][0]['id'], 'ANC-10')
        self.assertEqual(page['candidateFirst']['id'], 'ANC-2')
        self.assertEqual(len(index.impact_ranges('REQ-1', 'ART-SVA', 1, 40,
                                                verification=True, artifact_kind='sva')), 3)

    def test_mixed_test_and_sva_ranges_are_separate(self):
        rows = [dict(id='REQ-1', kind='Requirement', title='One', sourceAnchors=[]),
                dict(id='VP-1', kind='VerificationPattern', title='Case', profiles=[],
                     lifecycle='draft', requirements=['REQ-1'])]
        for kind in ('sva', 'checker', 'coverage', 'test'):
            aid, anchor = 'ART-' + kind.upper(), 'ANC-' + kind.upper()
            rows.extend([dict(id=aid, kind='Artifact', artifactKind=kind),
                         dict(id=anchor, kind='Anchor', valid=True, artifact=aid,
                              snapshot=dict(span=dict(startLine=5, endLine=5, startColumn=1, endColumn=4))),
                         dict(id='TR-' + kind.upper(), kind='Trace', **{'from': {'id': 'VP-1'}, 'to': {'id': aid}},
                              relation='observed_by', reviewState='approved', anchors=[dict(anchorId=anchor)])])
        index = BrowseIndex(rows)
        self.assertEqual(index.verification_page('REQ-1')['activeCount'], 4)
        self.assertEqual(index.verification_page('REQ-1', 'sva')['activeCount'], 1)
        self.assertEqual(index.verification_page('REQ-1', 'assertions')['activeCount'], 3)
        for kind in ('SVA', 'CHECKER', 'COVERAGE'):
            self.assertEqual(index.impact_ranges('REQ-1', 'ART-' + kind, 1, 10,
                verification=True, artifact_kind='assertions')[0]['id'], 'ANC-' + kind)
        self.assertEqual(index.impact_ranges('REQ-1', 'ART-TEST', 1, 10,
            verification=True, artifact_kind='assertions'), [])
        self.assertEqual(index.impact_ranges('REQ-1', 'ART-TEST', 1, 10,
                                             verification=True, artifact_kind='sva'), [])
        self.assertEqual(index.impact_ranges('REQ-1', 'ART-SVA', 1, 10,
                                             verification=True, artifact_kind='sva')[0]['id'], 'ANC-SVA')
        self.assertEqual(index.verification_step('REQ-1', 'sva')['id'], 'ANC-SVA')
        self.assertIsNone(index.verification_step('REQ-1', 'sva', 'ANC-SVA', 1))
        self.assertEqual(index.verification_step('REQ-1', 'test', direction=-1)['id'], 'ANC-TEST')
        for kind in ('checker', 'coverage'):
            anchor = index.verification_step('REQ-1', kind, direction=-1)
            self.assertEqual(anchor['id'], 'ANC-' + kind.upper())
            self.assertIsNone(index.verification_step('REQ-1', kind, anchor['id'], 1))
        with self.assertRaises(KeyError):
            index.verification_step('REQ-1', 'sva', 'ANC-TEST')

    def test_tests_group_includes_uvm_and_realized_links_without_assertions(self):
        rows = [dict(id='REQ-1', kind='Requirement', title='One', sourceAnchors=[]),
                dict(id='VP-1', kind='VerificationPattern', title='Case', profiles=[],
                     lifecycle='draft', requirements=['REQ-1'])]
        for kind, relation, state in [('test', 'realized_by', 'approved'),
                                      ('uvm', 'observed_by', 'proposed'),
                                      ('sva', 'observed_by', 'approved')]:
            aid, anchor = 'ART-' + kind.upper(), 'ANC-' + kind.upper()
            rows.extend([dict(id=aid, kind='Artifact', artifactKind=kind),
                         dict(id=anchor, kind='Anchor', valid=True, artifact=aid,
                              snapshot=dict(span=dict(startLine=5, endLine=5, startColumn=1, endColumn=4))),
                         dict(id='TR-' + kind.upper(), kind='Trace', **{'from': {'id': 'VP-1'}, 'to': {'id': aid}},
                              relation=relation, reviewState=state, anchors=[dict(anchorId=anchor)])])
        index = BrowseIndex(rows)
        page = index.verification_page('REQ-1', 'tests')
        self.assertEqual(page['activeCount'], 2)
        self.assertEqual([a['id'] for a in page['followActive']], ['ANC-TEST'])
        self.assertEqual(page['candidateFirst']['id'], 'ANC-UVM')
        self.assertIsNone(index.verification_page('REQ-1', 'sva')['candidateFirst'])
        for kind in ('TEST', 'UVM'):
            ranges = index.impact_ranges('REQ-1', 'ART-' + kind, 1, 10,
                                         verification=True, artifact_kind='tests')
            self.assertEqual(ranges[0]['id'], 'ANC-' + kind)
        self.assertEqual(index.impact_ranges('REQ-1', 'ART-SVA', 1, 10,
                                             verification=True, artifact_kind='tests'), [])


if __name__ == '__main__':
    unittest.main()
