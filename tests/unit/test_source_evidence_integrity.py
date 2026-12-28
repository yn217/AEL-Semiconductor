from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from source_evidence_links import build_ledger, inspect_link
from source_evidence_store import EvidenceStore, PreviewMismatch, preview_edit


TEXT = 'Reset中は受理しない。\nWrite受理時は更新する。ただし最終位置で戻る。'
MANIFEST = dict(documents={'A': dict(sourceId='D', digest='hash', text=TEXT, occurrences=['O'])})
REQUIREMENTS = {'R': dict(revision=1, fields={'/condition': dict(origin='EXPLICIT'),
                                              '/effect': dict(origin='EXPLICIT')})}


def link(lid, start, end, field='/effect', **extra):
    return dict(linkId=lid, requirementDraftId='R', requirementRevision=1, fieldPath=field, sourceId='D',
                occurrenceId='O', documentRevisionId='A', sourceDigest='hash', role='PRIMARY', quote=TEXT[start:end],
                locator=dict(kind='TEXT_SPAN', start=start, end=end, offsetUnit='UNICODE_CODE_POINT'), **extra)


class SourceEvidenceIntegrityTests(unittest.TestCase):
    def test_occurrence_and_view_must_be_proven(self):
        l = link('E', 0, 5)
        bad = dict(l, locator=dict(l['locator'], textView='NORMALIZED_UNKNOWN'))
        self.assertIn('L3_TEXT_VIEW_UNKNOWN', inspect_link(bad, MANIFEST, REQUIREMENTS)['diagnostics'])
        bad = dict(l, locator=dict(l['locator'], textView='OCCURRENCE'))
        self.assertIn('L2_OCCURRENCE_DIGEST_MISMATCH', inspect_link(bad, MANIFEST, REQUIREMENTS)['diagnostics'])
        multi = dict(documents={'A': dict(MANIFEST['documents']['A'], occurrences=['O', 'P'])})
        self.assertEqual(inspect_link(l, multi, REQUIREMENTS)['locationStatus'], 'UNRESOLVED')
        multi['documents']['A']['occurrenceRanges'] = {'O': (10, len(TEXT)), 'P': (0, 10)}
        self.assertIn('L3_OCCURRENCE_RANGE_MISMATCH', inspect_link(l, multi, REQUIREMENTS)['diagnostics'])

    def test_nested_sections_use_interval_union_and_partial_clauses_remain(self):
        sections = [dict(sectionId='parent', documentRevisionId='A', occurrenceId='O', start=0, end=len(TEXT)),
                    dict(sectionId='child', documentRevisionId='A', occurrenceId='O', start=0, end=5)]
        ledger = build_ledger([link('E', 0, 5)], MANIFEST, REQUIREMENTS, sections)
        self.assertEqual(ledger['sections'][0]['status'], 'PARTIALLY_LINKED')
        self.assertEqual(ledger['sections'][1]['status'], 'EXTRACTED')
        self.assertEqual(ledger['metrics']['characterCoverage'], 5 / len(TEXT))

    def test_human_support_and_inference_premises_are_separate(self):
        l = link('E', 0, 5, semanticStatus='SUPPORTED', reviewStatus='APPROVED')
        ledger = build_ledger([l], MANIFEST, REQUIREMENTS, [])
        self.assertFalse(ledger['semanticallyApprovable']['R'])
        self.assertEqual(ledger['metrics']['semanticReviewRate'], 0)
        inferred = {'R': dict(revision=1, fields={'/effect': dict(origin='INFERRED', assumptions=['A'])})}
        self.assertEqual(build_ledger([l], MANIFEST, inferred, [])['fields'][0]['status'], 'INFERENCE_PREMISE_MISSING')
        premise = dict(l, role='DERIVATION_PREMISE', approvedBy='reviewer')
        ledger = build_ledger([premise], MANIFEST, inferred, [])
        self.assertEqual(ledger['fields'][0]['status'], 'INFERENCE_PREMISES_EVIDENCED')
        self.assertTrue(ledger['semanticallyApprovable']['R'])

    def test_edit_preview_binds_added_payload_and_snapshots_keep_removed_links(self):
        first, other = link('E', 0, 5), link('F', 6, 10)
        store = EvidenceStore()
        self.addCleanup(store.close)
        store.commit([first], build_ledger([first], MANIFEST, REQUIREMENTS, []), 'human', 'import', 0)
        preview = preview_edit([first], [other])
        changed = dict(other, quote='changed')
        self.assertNotEqual(preview['digest'], preview_edit([first], [changed])['digest'])
        with self.assertRaises(PreviewMismatch):
            store.commit([changed], build_ledger([changed], MANIFEST, REQUIREMENTS, []),
                         'human', 'edit', 1, preview['digest'])
        store.commit([other], build_ledger([other], MANIFEST, REQUIREMENTS, []), 'human', 'edit', 1, preview['digest'])
        self.assertEqual(store.snapshot(1)['links'][0]['linkId'], 'E')
        self.assertEqual(store.snapshot(2)['links'][0]['linkId'], 'F')

    def test_scoped_edit_preserves_other_shards_links_and_obligations(self):
        store = EvidenceStore()
        self.addCleanup(store.close)
        first, other = link('E', 0, 5), link('F', 6, 10)
        other['requirementDraftId'] = 'OTHER'
        store.commit([first, other], build_ledger([first, other], MANIFEST, REQUIREMENTS, []), 'human', 'import', 0)
        preview = preview_edit([first], [])
        store.commit([], build_ledger([], MANIFEST, REQUIREMENTS, []), 'human', 'remove', 1,
                     preview['digest'], scope_link_ids=['E'])
        self.assertEqual([l['linkId'] for l in store.links()], ['F'])


if __name__ == '__main__':
    unittest.main()
