from pathlib import Path
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from source_evidence_links import build_ledger, inspect_link, mark_stale, normalize, _quote_indexes, _has_second_occurrence

TEXT = ('Reset中はWrite要求を受理しない。\n'
        'Write受理時はWrite Pointerを更新する。ただし最終アドレスの場合は先頭に戻る。\n'
        'Write Pointerの幅は4 bitとする。')
A = (0, TEXT.index('\n'))
B0 = TEXT.index('\n') + 1
B_END = TEXT.index('\n', B0)
EXC = TEXT.index('ただし')
C0 = B_END + 1
MANIFEST = {'documents': {'REV-A': {'sourceId': 'SRC-1', 'digest': 'd1', 'text': TEXT, 'occurrences': ['OCC-1']}}}
SECTIONS = [dict(sectionId=n, documentRevisionId='REV-A', occurrenceId='OCC-1', start=s, end=e)
            for n, s, e in (('A', *A), ('B-main', B0, EXC), ('B-exc', EXC, B_END), ('C', C0, len(TEXT)))]


def req(**fields):
    return dict(revision=1, fields={k: dict(origin=v) for k, v in fields.items()})


def link(lid, rid, field, start, end, role='PRIMARY', **kw):
    d = dict(linkId=lid, requirementDraftId=rid, requirementRevision=1, fieldPath=field,
             sourceId='SRC-1', occurrenceId='OCC-1', documentRevisionId='REV-A',
             locator=dict(kind='TEXT_SPAN', start=start, end=end, offsetUnit='UNICODE_CODE_POINT'),
             quote=TEXT[start:end], role=role, sourceDigest='d1')
    return d | kw


REQS = {'R1': req(**{'/condition': 'EXPLICIT', '/effect': 'EXPLICIT'}),
        'R2': req(**{'/effect': 'EXPLICIT'}),
        'R5': req(**{'/effect': 'INFERRED'})}


class LinkTest(unittest.TestCase):
    def test_malformed_quote_and_locator_are_reported_without_navigation(self):
        candidate = link('BAD', 'R1', '/effect', *A)
        for quote in (None, 42, [], ''):
            result = inspect_link(dict(candidate, quote=quote), MANIFEST, REQS)
            self.assertEqual(result['quoteStatus'], 'MISMATCH')
            self.assertIn('L4_QUOTE_MISSING_OR_MALFORMED', result['diagnostics'])
        result = inspect_link(dict(candidate, locator=['invalid']), MANIFEST, REQS)
        self.assertEqual(result['locationStatus'], 'UNRESOLVED')
        self.assertIn('L3_LOCATOR_MALFORMED', result['diagnostics'])
        ledger = build_ledger([dict(candidate, locator=['invalid'])], MANIFEST, REQS, [])
        self.assertIn('L3_LOCATOR_MALFORMED', ledger['linkResults']['BAD']['diagnostics'])

    def test_approval_dropped_when_quote_or_field_is_invalid(self):
        for candidate in (link('E1', 'R1', '/effect', *A, quote='別の引用',
                               reviewStatus='APPROVED', approvedBy='reviewer'),
                          link('E2', 'R1', '/missing', *A,
                               reviewStatus='APPROVED', approvedBy='reviewer')):
            result = inspect_link(candidate, MANIFEST, REQS)
            self.assertEqual(result['reviewStatus'], 'PENDING')
            self.assertIn('REVIEW_APPROVAL_DROPPED', result['diagnostics'])

    def test_batched_quote_ambiguity_matches_native_search(self):
        unique = [f"節{i:04d}の条件と動作を確認する。" for i in range(250)]
        text = "".join(unique) + "重複重複重複重複重複"
        quotes = unique + ["重複重複重複重複", "存在しない引用文字列"]
        manifest = dict(documents={"R": dict(text=text)})
        links = [dict(documentRevisionId="R", locator=dict(kind="TEXT_SPAN"), quote=q) for q in quotes]
        indexed = _quote_indexes(links, manifest)[("R", None)]
        for q in quotes:
            if q in indexed:
                self.assertEqual(indexed[q], _has_second_occurrence(text, q), q)
        self.assertTrue(indexed["重複重複重複重複"])

    def ledger(self, links, reqs=REQS):
        return build_ledger(links, MANIFEST, reqs, SECTIONS)

    def test_fifo_exception_clause_unmapped_and_inference_not_approvable(self):
        L = [link('E1', 'R1', '/condition', 0, 7, 'CONDITION'),
             link('E2', 'R1', '/effect', 7, A[1], 'EFFECT'),
             link('E3', 'R2', '/effect', B0, EXC)]
        led = self.ledger(L)
        self.assertEqual(led['unmappedSections'], ['B-exc', 'C'])
        r5 = [f for f in led['fields'] if f['requirementDraftId'] == 'R5'][0]
        self.assertEqual(r5['status'], 'INFERENCE_PREMISE_MISSING')
        self.assertTrue(led['approvable']['R1'])

    def test_field_gaps_distinguished_and_many_to_many(self):
        L = [link('E1', 'R1', '/condition', 0, 7, 'CONDITION'),
             link('E2', 'R2', '/effect', 7, A[1], 'EFFECT', ),
             link('E3', 'R2', '/effect', B0, EXC)]
        led = self.ledger(L)
        st = {(f['requirementDraftId'], f['fieldPath']): f['status'] for f in led['fields']}
        self.assertEqual(st[('R1', '/condition')], 'EVIDENCED')
        self.assertEqual(st[('R1', '/effect')], 'NO_EVIDENCE')
        self.assertFalse(led['approvable']['R1'])
        self.assertEqual(len(led['requirementToSources']['R2/effect']), 2)
        self.assertEqual(led['sourceToRequirements']['A'], [('R1', '/condition'), ('R2', '/effect')])

    def test_rejects_stale_digest_range_and_old_revision(self):
        bad = [link('X1', 'R1', '/effect', 0, 5, sourceDigest='zzz'),
               link('X2', 'R1', '/effect', 0, 5, locator=dict(kind='TEXT_SPAN', start=0, end=10**6,
                                                              offsetUnit='UNICODE_CODE_POINT')),
               link('X3', 'R1', '/effect', 0, 5, documentRevisionId='REV-OLD'),
               link('X4', 'R1', '/effect', 0, 5, requirementRevision=9)]
        led = self.ledger(bad)
        r = led['linkResults']
        self.assertIn('L2_DIGEST_MISMATCH', r['X1']['diagnostics'])
        self.assertIn('L3_LOCATOR_OUT_OF_RANGE', r['X2']['diagnostics'])
        self.assertIn('L2_REVISION_UNKNOWN', r['X3']['diagnostics'])
        self.assertIn('L1_REQUIREMENT_REVISION_MISMATCH', r['X4']['diagnostics'])
        self.assertEqual(led['unmappedSections'], ['A', 'B-main', 'B-exc', 'C'])

    def test_superseded_revision_is_stale_and_approval_not_inherited(self):
        l = link('E1', 'R1', '/effect', 0, 7, reviewStatus='APPROVED')
        res = build_ledger([l], MANIFEST, REQS, SECTIONS, current_revisions={'SRC-1': 'REV-B'})
        self.assertEqual(res['linkResults']['E1']['locationStatus'], 'STALE')
        self.assertEqual(res['linkResults']['E1']['reviewStatus'], 'STALE')
        m = mark_stale([l], 'SRC-1', 'REV-B')[0]
        self.assertEqual((m['locationStatus'], m['reviewStatus']), ('STALE', 'STALE'))

    def test_unicode_offsets_newline_and_normalization(self):
        s = TEXT.index('Write受理時')
        self.assertEqual(inspect_link(link('U', 'R1', '/effect', s, s + 7), MANIFEST, REQS)['quoteStatus'], 'EXACT')
        l = link('N', 'R1', '/effect', 0, 7, quote='Reset中は')
        self.assertEqual(inspect_link(l, MANIFEST, REQS)['quoteStatus'], 'EXACT')
        l = link('N2', 'R1', '/effect', C0, C0 + 16, quote='Write  Pointerの幅は')
        self.assertEqual(inspect_link(l, MANIFEST, REQS)['quoteStatus'], 'NORMALIZED')
        self.assertEqual(normalize('a\n  b'), 'a b')

    def test_negation_number_unit_changes_are_not_matches(self):
        l = link('M1', 'R1', '/effect', C0, len(TEXT), quote='Write Pointerの幅は8 bitとする。')
        self.assertEqual(inspect_link(l, MANIFEST, REQS)['quoteStatus'], 'MISMATCH')
        l = link('M2', 'R1', '/effect', 0, A[1], quote='Reset中はWrite要求を受理する。')
        self.assertEqual(inspect_link(l, MANIFEST, REQS)['quoteStatus'], 'MISMATCH')
        l = link('M3', 'R1', '/effect', C0, len(TEXT), quote='Write Pointerの幅は4 byteとする。')
        self.assertEqual(inspect_link(l, MANIFEST, REQS)['quoteStatus'], 'MISMATCH')
        self.assertFalse(self.ledger([l])['sections'][3]['status'] == 'EXTRACTED')

    def test_ambiguous_quote_occurrences_kept_not_chosen(self):
        text = 'Write許可。Write許可。'
        man = {'documents': {'REV-A': {'sourceId': 'SRC-1', 'digest': 'd1', 'text': text, 'occurrences': ['OCC-1']}}}
        l = link('D', 'R1', '/effect', 0, 3, quote='Write許可')
        l['locator'] = dict(kind='TEXT_SPAN', start=0, end=7, offsetUnit='UNICODE_CODE_POINT')
        res = inspect_link(dict(l, quote='Write許可。'), man, REQS)
        self.assertIn('L4_QUOTE_AMBIGUOUS_OCCURRENCES', res['diagnostics'])
        mis = inspect_link(dict(l, quote='Write許可。X'), man, REQS)
        self.assertEqual(mis['quoteStatus'], 'PARTIAL')

    def test_repeated_quote_candidates_are_bounded(self):
        man = {'documents': {'REV-A': {'sourceId': 'SRC-1', 'digest': 'd1',
                                       'text': 'x' + 'z' * 10000, 'occurrences': ['OCC-1']}}}
        item = link('D', 'R1', '/effect', 0, 1, quote='z')
        item['locator'] = dict(kind='TEXT_SPAN', start=0, end=1, offsetUnit='UNICODE_CODE_POINT')
        result = inspect_link(item, man, REQS)
        self.assertEqual(len(result['quoteCandidates']), 64)
        self.assertTrue(result['quoteCandidatesTruncated'])

    def test_non_text_locators_are_unresolved_not_verified(self):
        l = link('F', 'R1', '/effect', 0, 1, locator=dict(kind='FIGURE_REGION', bbox=[0, 0, 1, 1]))
        res = inspect_link(l, MANIFEST, REQS)
        self.assertEqual((res['locationStatus'], res['quoteStatus']), ('UNRESOLVED', 'NOT_TEXT'))
        ext = link('G', 'R1', '/effect', 0, 1, documentRevisionId='EXT-1', external=True)
        self.assertEqual(inspect_link(ext, MANIFEST, REQS)['locationStatus'], 'UNRESOLVED')
        self.assertEqual(self.ledger([l])['sections'][0]['status'], 'UNMAPPED')

    def test_non_text_candidates_require_current_field_and_allowed_role(self):
        manifest = {'documents': {'REV-A': dict(MANIFEST['documents']['REV-A'],
            tables={'T1': dict(rows=2, cols=2)})}}
        cell = dict(kind='TABLE_CELL', tableId='T1', row=0, col=1)
        links = [
            link('good', 'R1', '/effect', 0, 1, locator=cell),
            link('old', 'R1', '/effect', 0, 1, locator=cell, requirementRevision=0),
            link('missing', 'R1', '/absent', 0, 1, locator=cell),
            link('role', 'R1', '/condition', 0, 1, locator=cell, role='EFFECT'),
        ]
        ledger = build_ledger(links, manifest, REQS, [],
                              role_field_map={'/condition': ['CONDITION']})
        fields = {(f['requirementDraftId'], f['fieldPath']): f for f in ledger['fields']}
        self.assertEqual(fields['R1', '/effect']['nonTextCandidateLinkIds'], ['good'])
        self.assertEqual(fields['R1', '/condition']['nonTextCandidateLinkIds'], [])
        self.assertIn('L1_REQUIREMENT_REVISION_MISMATCH', ledger['linkResults']['old']['diagnostics'])
        self.assertIn('L1_FIELD_MISSING', ledger['linkResults']['missing']['diagnostics'])

    def test_contradicting_links_both_kept(self):
        L = [link('E1', 'R1', '/effect', 0, 7), link('E2', 'R1', '/effect', 7, A[1], 'CONTRADICTS')]
        led = self.ledger(L)
        f = [x for x in led['fields'] if x['fieldPath'] == '/effect' and x['requirementDraftId'] == 'R1'][0]
        self.assertEqual((f['supportLinkIds'], f['contradictLinkIds'], f['status']),
                         (['E1'], ['E2'], 'CONTRADICTORY_EVIDENCE'))
        self.assertEqual(led['sections'][0]['status'], 'CONFLICT')

    def test_duplicates_and_nested_ranges_counted_once(self):
        L = [link('E1', 'R1', '/effect', 0, 10), link('E2', 'R1', '/effect', 0, 10),
             link('E3', 'R2', '/effect', 3, 8)]
        led = self.ledger(L)
        self.assertEqual(led['duplicates'], ['E2'])
        self.assertEqual(led['sections'][0]['coveredCodePoints'], 10)
        self.assertEqual(len(led['requirementToSources']['R1/effect']), 1)

    def test_context_not_support_ai_cannot_approve_and_null_rates(self):
        L = [link('E1', 'R1', '/effect', 0, 7, 'CONTEXT'),
             link('E2', 'R2', '/effect', 0, 7, reviewStatus='APPROVED', proposedBy='AI')]
        led = self.ledger(L)
        self.assertEqual(led['linkResults']['E2']['reviewStatus'], 'PENDING')
        self.assertEqual(led['sections'][0]['linkIds'], ['E2'])
        empty = build_ledger([], MANIFEST, {}, [])
        self.assertIsNone(empty['metrics']['sectionMappingRate'])
        self.assertIsNone(empty['metrics']['quoteMatchRate'])

    def test_table_header_and_semantic_rates_separate(self):
        led = self.ledger([link('E1', 'R1', '/effect', 0, 7, semanticStatus='SUPPORTED')])
        m = led['metrics']
        self.assertEqual(m['semanticCandidateRate'], 1)
        self.assertEqual(m['semanticReviewRate'], 0)
        self.assertEqual(m['sectionMappingRate'], 0)
        self.assertEqual(led['partiallyLinkedSections'], ['A'])
        self.assertEqual(m['quoteMatchRate'], 1)

    def test_scale_index_no_all_pairs(self):
        text = '行。' * 20000
        man = {'documents': {'REV-A': {'sourceId': 'SRC-1', 'digest': 'd1', 'text': text, 'occurrences': ['OCC-1']}}}
        secs = [dict(sectionId=f'S{i}', documentRevisionId='REV-A', occurrenceId='OCC-1', start=2*i, end=2*i+2)
                for i in range(2000)]
        reqs = {f'R{i}': req(**{'/effect': 'EXPLICIT'}) for i in range(2000)}
        links = [link(f'E{i}', f'R{i}', '/effect', 2*i, 2*i+2, quote='行。') for i in range(2000)]
        for l in links:
            l['quote'] = '行。'
        t = time.time()
        led = build_ledger(links, man, reqs, secs)
        self.assertEqual(led['metrics']['sectionMappingRate'], 1)
        self.assertLess(time.time() - t, 60)


if __name__ == '__main__':
    unittest.main()
