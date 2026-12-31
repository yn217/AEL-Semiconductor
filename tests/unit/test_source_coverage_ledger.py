from pathlib import Path
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from source_coverage_ledger import aggregate, axis_counts, current_view, filter_items, find_unprocessed, ratio, validate_result, validate_scope


class ExpectedApprovalTests(unittest.TestCase):
    def test_approval_uses_original_denominator(self):
        s = scope([unit('P1', count=3)], [
            entry('E1', review='APPROVED'), entry('E2', state='PENDING'), entry('E3')])
        result = aggregate(s)
        self.assertEqual(result['approvalAgainstExpected']['denominator'], 3)
        self.assertEqual(result['approvalAgainstExpected']['numerator'], 1)
        self.assertEqual(result['completionRemaining'], 2)


def scope(units, entries, docs=None, **kw):
    base = dict(coverageScopeId='COV', projectId='P', snapshotId='S', profileId='p', inventoryDigest='i', decompositionDigest='d',
                policyVersion='c1', denominatorState='FIXED',
                documents=docs if docs is not None else [dict(sourceId='SRC', registration='REGISTERED')],
                units=units, entries=entries)
    return dict(base, **kw)


def unit(ref, decomposition='COMPLETE', kind='pdf-page', count=1):
    return dict(unitRef=ref, kind=kind, sourceId='SRC', decomposition=decomposition, elementCount=count)


def entry(eid, ref='P1', state='COMPLETE', disp='EXTRACTED', review='PENDING', **kw):
    base = dict(entryId=eid, sourceId='SRC', unitRef=ref, processingRole='PRIMARY', processingState=state,
                disposition=disp, reviewState=review, attemptRefs=['A-' + eid])
    if disp == 'EXTRACTED':
        base['requirementRefs'] = ['R-' + eid]
    return dict(base, **kw)


class RatioTests(unittest.TestCase):
    def test_zero_denominator_is_null_and_rounding_never_hides_remainder(self):
        r = ratio(0, 0, 'FIXED', 'x')
        self.assertEqual((r['percent'], r['complete']), (None, False))
        r = ratio(9999, 10000, 'FIXED', 'x')
        self.assertEqual((r['percent'], r['complete']), (99.99, False))
        self.assertTrue(ratio(5, 5, 'PROVISIONAL', 'x')['provisional'])
        self.assertFalse(ratio(5, 5, 'PROVISIONAL', 'x')['complete'])


class AggregateTests(unittest.TestCase):
    def test_context_child_does_not_remove_primary_obligation(self):
        entries = [entry('P', state='PENDING'), entry('C', parentId='P', processingRole='CONTEXT')]
        view = current_view(scope([unit('P1')], entries))
        self.assertEqual([r['entryId'] for r in view['rows']], ['P'])
        self.assertEqual(view['contextOnly'], ['C'])
        self.assertEqual(view['containers'], [])

    def test_conflicting_completed_results_do_not_count_as_approved(self):
        entries = [entry('E1', elementId='X', review='APPROVED'),
                   entry('E2', elementId='X', disp='NO_REQUIREMENT', reason='heading',
                         sourcePosition='p1', review='APPROVED')]
        for ordered in (entries, list(reversed(entries))):
            result = aggregate(scope([unit('P1')], ordered))
            self.assertEqual(result['approvalAgainstExpected']['numerator'], 0)
            row = current_view(scope([unit('P1')], ordered))['rows'][0]
            self.assertEqual(row['reasons'], ['CONFLICTING_COMPLETED_RESULTS'])

    def test_unknown_or_missing_elements_never_fix_denominator(self):
        for u, entries in ((unit('P1', count=None), [entry('E1')]),
                           (unit('P1', count=2), [entry('E1')])):
            current = scope([u], entries)
            result = aggregate(current)
            self.assertEqual(result['scope']['denominatorState'], 'PROVISIONAL')
            self.assertFalse(result['sourceProcessing']['complete'])
            self.assertTrue(find_unprocessed(current)['items'])
        missing = aggregate(scope([unit('P1', count=2)], [entry('E1')]))
        self.assertEqual(missing['unitsWithElementCountMismatch'], ['P1'])

    def test_scope_digest_is_project_scoped(self):
        a = scope([unit('P1')], [entry('E1')])
        b = dict(a, projectId='OTHER')
        self.assertNotEqual(aggregate(a)['scope']['scopeDigest'], aggregate(b)['scope']['scopeDigest'])

    def test_one_unprocessed_page_in_500_is_not_complete(self):
        units = [unit('P%d' % i) for i in range(500)]
        units[7] = unit('P7', 'PENDING', count=None)
        got = aggregate(scope(units, [entry('E%d' % i, 'P%d' % i) for i in range(500) if i != 7]))
        page = got['unitProcessing']['pdf-page']
        self.assertEqual((page['numerator'], page['denominator']), (499, 500))
        self.assertEqual(got['scope']['denominatorState'], 'PROVISIONAL')
        self.assertIn('DENOMINATOR_PROVISIONAL', got['warnings'])
        self.assertEqual(got['unitsWithUnknownElementCount'], ['P7'])
        self.assertFalse(got['semanticCoverageProven'])
        self.assertIn(dict(ref='P7', category='DECOMPOSITION_PENDING'), find_unprocessed(scope(units, []))['items'])

    def test_spec_example_8420_counts_match_detail(self):
        spec = [('COMPLETE', 7000), ('PARTIAL', 400), ('FAILED', 120), ('PENDING', 900)]
        entries, n = [], 0
        disp = ['EXTRACTED'] * 5200 + ['NO_REQUIREMENT'] * 1000 + ['NOT_APPLICABLE'] * 500 + ['UNCERTAIN'] * 200 + ['CONFLICT'] * 100
        for state, count in spec:
            for k in range(count):
                d = disp[k] if state == 'COMPLETE' else 'UNKNOWN'
                extra = dict(reason='r', sourcePosition='p') if d in ('NO_REQUIREMENT', 'NOT_APPLICABLE') else {}
                approved = state == 'COMPLETE' and k < 4800
                entries.append(entry('E%d' % n, state=state, disp=d, review='APPROVED' if approved else 'PENDING', **extra))
                n += 1
        got = aggregate(scope([unit('P1', count=8420)], entries))
        sp = got['sourceProcessing']
        self.assertEqual((sp['numerator'], sp['denominator'], sp['percent']), (7000, 8420, 83.14))
        self.assertEqual(got['sourceDisposition'], dict(UNKNOWN=0, EXTRACTED=5200, NO_REQUIREMENT=1000,
                                                        NOT_APPLICABLE=500, UNCERTAIN=200, CONFLICT=100))
        rv = got['sourceReview']
        self.assertEqual((rv['numerator'], rv['denominator'], rv['percent']), (4800, 7000, 68.57))
        self.assertEqual(sum(len(v) for v in got['details']['byState'].values()), 8420)

    def test_attempts_duplicates_and_context_are_not_double_counted(self):
        entries = [entry('E1', attemptRefs=['A1', 'A2', 'A2'], elementId='X'),
                   entry('E1b', state='FAILED', disp='UNKNOWN', elementId='X'),
                   dict(entry('C1'), processingRole='CONTEXT', sourceId='SRC-B')]
        s = scope([unit('P1')], entries)
        got = aggregate(s)
        self.assertEqual((got['sourceProcessing']['denominator'], got['sourceProcessing']['numerator']), (1, 1))
        self.assertEqual(got['contextOnly'], 1)
        self.assertEqual(current_view(s)['rows'][0]['attempts'], 2)

    def test_containers_are_not_counted_with_their_cells(self):
        entries = [entry('T', disp='UNKNOWN', state='PENDING'), entry('C1', parentId='T'), entry('C2', parentId='T')]
        self.assertEqual(aggregate(scope([unit('P1')], entries))['sourceProcessing']['denominator'], 2)

    def test_empty_or_unreasoned_results_are_not_complete_dispositions(self):
        entries = [entry('E1', disp='EXTRACTED', requirementRefs=[]), entry('E2', disp='NO_REQUIREMENT'),
                   entry('E3', disp='NOT_APPLICABLE', reason='hdr', sourcePosition='p1', review='APPROVED')]
        s = scope([unit('P1', count=3)], entries)
        got = aggregate(s)
        self.assertEqual((got['sourceDisposition']['UNKNOWN'], got['sourceDisposition']['NOT_APPLICABLE']), (2, 1))
        cats = {i['ref']: i['category'] for i in find_unprocessed(s)['items']}
        self.assertEqual(cats, dict(E1='UNKNOWN_DISPOSITION', E2='UNKNOWN_DISPOSITION'))

    def test_unapproved_exclusions_uncertain_conflict_and_stale(self):
        entries = [entry('E1', disp='NO_REQUIREMENT', reason='r', sourcePosition='p'), entry('E2', disp='UNCERTAIN'),
                   entry('E3', disp='CONFLICT'),
                   entry('E4', inputDigest='new', resultInputDigest='old', review='APPROVED')]
        s = scope([unit('P1', count=4)], entries)
        got = aggregate(s)
        self.assertEqual(got['sourceProcessing']['byState']['STALE'], 1)
        self.assertEqual(got['sourceReview']['numerator'], 0)
        cats = {i['ref']: i['category'] for i in find_unprocessed(s)['items']}
        self.assertEqual(cats, dict(E1='NO_REQUIREMENT_UNAPPROVED', E2='UNCERTAIN', E3='CONFLICT', E4='STALE'))

    def test_revision_mismatch_and_changed_footnote_make_results_stale(self):
        entries = [entry('E1', revisionId='REV-A', currentRevisionId='REV-B', review='APPROVED'),
                   entry('E2', contextDigest='fn-new', resultContextDigest='fn-old', review='APPROVED'),
                   entry('E3', contextDigest='fn-1', resultContextDigest='fn-1', review='APPROVED'),
                   entry('E4', revisionId='REV-A', currentRevisionId='REV-A')]
        s = scope([unit('P1', count=4)], entries)
        got = aggregate(s)
        self.assertEqual(got['details']['byState']['STALE'], ['E1', 'E2'])
        self.assertEqual(got['details']['byState']['COMPLETE'], ['E3', 'E4'])
        self.assertEqual(got['sourceProcessing']['numerator'], 2)
        self.assertEqual(got['sourceReview']['numerator'], 1)
        self.assertEqual(got['sourceDisposition']['EXTRACTED'], 2)
        cats = {i['ref']: i['category'] for i in find_unprocessed(s)['items']}
        self.assertEqual(cats, dict(E1='STALE', E2='STALE'))
        self.assertEqual({r['entryId']: r['review'] for r in current_view(s)['rows']}['E1'], 'STALE')

    def test_axes_are_counted_independently(self):
        s = scope([unit('P1'), unit('P2', 'FAILED')], [entry('E1'), entry('E2', state='FAILED', disp='UNKNOWN')],
                  docs=[dict(sourceId='SRC', registration='REGISTERED'), dict(sourceId='X', registration='MISSING')])
        base = axis_counts(s)
        self.assertEqual(base['registration']['MISSING'], 1)
        self.assertEqual(base['decomposition']['FAILED'], 1)
        self.assertEqual((base['processing']['COMPLETE'], base['processing']['FAILED']), (1, 1))
        self.assertEqual(base['denominator'], 'FIXED')
        changed = axis_counts(dict(s, entries=[entry('E1', review='APPROVED'), entry('E2', state='FAILED', disp='UNKNOWN')]))
        for axis in ('registration', 'decomposition', 'processing', 'disposition'):
            self.assertEqual(changed[axis], base[axis])
        self.assertEqual((base['review']['APPROVED'], changed['review']['APPROVED']), (0, 1))

    def test_filter_keeps_overall_denominator_and_pages(self):
        entries = [entry('E%d' % i, state='FAILED' if i < 5 else 'COMPLETE', disp='UNKNOWN' if i < 5 else 'EXTRACTED')
                   for i in range(20)]
        s = scope([unit('P1')], entries)
        got = filter_items(s, ['FAILED'], offset=2, limit=2)
        self.assertEqual((got['matched'], len(got['page']), got['overall']['denominator']), (5, 2, 20))
        self.assertEqual(filter_items(s, [])['matched'], 0)

    def test_partial_ranges_unsupported_documents_and_unresolved_references_stay_visible(self):
        docs = [dict(sourceId='SRC', registration='REGISTERED', unresolvedReferences=['EXT']),
                dict(sourceId='IMG', registration='UNSUPPORTED')]
        region = dict(kind='pdf-region', page=82, reason='FIGURE_NOT_ANALYZED')
        got = aggregate(scope([unit('P1')], [entry('E1', unprocessedRanges=[region])], docs=docs))
        self.assertEqual(got['sourceProcessing']['byState']['PARTIAL'], 1)
        doc = got['documentInventory']
        self.assertEqual((got['unresolvedRegions']['count'], doc['numerator'], doc['denominator']), (1, 1, 2))
        self.assertEqual(got['scope']['denominatorState'], 'PROVISIONAL')
        cats = {i['category'] for i in find_unprocessed(scope([unit('P1')], [], docs=docs))['items']}
        self.assertTrue({'UNSUPPORTED', 'UNRESOLVED_REFERENCE', 'NO_ENTRIES'} <= cats)

    def test_fixed_requires_complete_decomposition_and_zero_denominator_is_not_100(self):
        self.assertEqual(aggregate(scope([unit('P1')], [entry('E1')]))['scope']['denominatorState'], 'FIXED')
        got = aggregate(scope([], [], docs=[]))
        self.assertEqual((got['sourceProcessing']['percent'], got['sourceProcessing']['complete']), (None, False))

    def test_rebuild_is_deterministic_and_scale(self):
        entries = [entry('E%d' % i, 'P%d' % (i % 2000)) for i in range(20000)]
        s = scope([unit('P%d' % i) for i in range(2000)], entries)
        start = time.perf_counter()
        first = aggregate(s)
        self.assertLess(time.perf_counter() - start, 5)
        self.assertEqual(first, aggregate(dict(s, entries=list(reversed(entries)))))


class ValidationTests(unittest.TestCase):
    def test_invalid_scope_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_scope(scope([unit('P1')], [entry('E1', ref='NOPE')]))
        with self.assertRaises(ValueError):
            validate_scope(scope([unit('P1')], [entry('E1'), entry('E1')]))
        with self.assertRaises(ValueError):
            validate_scope(scope([unit('P1')], [entry('E1', parentId='X')]))
        with self.assertRaises(ValueError):
            validate_scope(dict(scope([], []), denominatorState='DONE'))

    def manifest(self):
        return dict(primaryIds=['A', 'B', 'C'], revisionId='R1', knownIds=['A', 'B', 'C', 'Z'],
                    inputDigests=dict(A='h1', B='h2', C='h3'))

    def item(self, rid, **kw):
        digests = dict(A='h1', B='h2', C='h3')
        return dict(dict(id=rid, revisionId='R1', inputDigest=digests.get(rid), disposition='EXTRACTED'), **kw)

    def test_result_acceptance_detects_each_failure(self):
        got = validate_result(self.manifest(), dict(complete=True, items=[self.item('A')]))
        self.assertEqual((got['accepted'], got['missing'], got['partial']), (['A'], ['B', 'C'], True))
        got = validate_result(self.manifest(), dict(items=[self.item('A'), self.item('A'), self.item('Q'), self.item('Z'),
                                                          self.item('B', revisionId='R0'), self.item('C', inputDigest='bad')]))
        kinds = sorted(p['kind'] for p in got['problems'])
        self.assertEqual(kinds, ['DIGEST_MISMATCH', 'DUPLICATE_ID', 'RANGE_OR_UNKNOWN_ID', 'REVISION_MISMATCH', 'UNKNOWN_ID'])
        self.assertEqual(got['accepted'], [])  # Duplicate A is ambiguous and must be reviewed.
        got = validate_result(self.manifest(), dict(items=[self.item('A'), self.item('B'), self.item('C')], truncated=True))
        self.assertEqual((got['hold'], got['accepted']), (True, []))
        self.assertTrue(validate_result(self.manifest(), 'not json')['hold'])
        got = validate_result(self.manifest(), dict(items=[self.item('A', disposition='NO_REQUIREMENT')]))
        self.assertEqual(got['problems'][0]['kind'], 'REASON_OR_POSITION_MISSING')
        ok = validate_result(self.manifest(), dict(items=[self.item(x) for x in 'ABC']))
        self.assertEqual((ok['accepted'], ok['problems'], ok['hold']), (['A', 'B', 'C'], [], False))


class FilterStreamingTests(unittest.TestCase):
    def test_streamed_digest_matches_canonical_json(self):
        import source_coverage_ledger as ledger
        s = scope([], [])
        rows = [dict(entryId=x) for x in ('plain', '日本語', 'quote"slash\\')]
        legacy = ledger._digest(dict(id=s['coverageScopeId'], project=s['projectId'], snapshot=s['snapshotId'],
                                     profile=s['profileId'], inventory=s['inventoryDigest'],
                                     decomposition=s['decompositionDigest'], policy=s['policyVersion'],
                                     entries=[r['entryId'] for r in rows]))
        self.assertEqual(ledger.scope_digest(s, iter(rows)), legacy)

    def test_compact_summary_preserves_counts_and_bounds_regions(self):
        s = scope([unit('P1', count=2)], [entry('E1', unprocessedRanges=[{'line': 1}, {'line': 2}]),
                                          entry('E2', state='FAILED')])
        full = aggregate(s)
        compact = aggregate(s, compact=True, region_limit=1)
        full.pop('details')
        full['unresolvedRegions']['regions'] = full['unresolvedRegions']['regions'][:1]
        self.assertEqual(compact, full)

    def test_filtered_page_matches_full_oracle_without_aggregate(self):
        from unittest.mock import patch
        import source_coverage_ledger as ledger
        s = scope([unit('P1', count=30)], [entry(f'E{i:02}', state='FAILED' if i % 2 else 'PENDING')
                                           for i in reversed(range(30))])
        expected = [i for i in find_unprocessed(s)['items'] if i['category'] == 'FAILED']
        digest = aggregate(s)['scope']['scopeDigest']
        with patch.object(ledger, 'aggregate', side_effect=AssertionError('full aggregate')):
            got = ledger.filter_items(s, ['FAILED'], 3, 4)
        self.assertEqual((got['matched'], got['page']), (len(expected), expected[3:7]))
        self.assertEqual(got['overall'], dict(denominator=30, scopeDigest=digest))


if __name__ == '__main__':
    unittest.main()
