from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from extraction_perspectives import (add_perspective, change_perspective, check_results, common_library, disable_perspective,
                                     expected_count, iter_obligations, library_digest, page_obligations, stale_results,
                                     summarize, unprocessed_obligations, validate_library)

TEXT = 'FIFOはFullでない場合にWrite要求を受理する。ただしReset中はWrite要求を受理しない。'


def occurrences(n):
    return [dict(occurrenceId='OCC-%04d' % i, role='PRIMARY') for i in range(n)]


def result(occ, pid, rev=1, disposition='NO_REQUIREMENT', **extra):
    base = dict(scopeId='S', occurrenceId=occ, perspectiveId=pid, perspectiveRevision=rev, processingState='COMPLETE',
                disposition=disposition, reviewState='PENDING', requirementRefs=[], sourceEvidence=[], unresolvedReferences=[])
    if disposition == 'NO_REQUIREMENT':
        base['reason'] = 'この原文に明示要求が見つからない'
    base.update(extra)
    return base


def extracted(occ, pid, ref, quote='Reset中はWrite要求を受理しない。'):
    return result(occ, pid, disposition='EXTRACTED', requirementRefs=[ref],
                  sourceEvidence=[dict(quote=quote, locatorRef='LOC-001')])


class LibraryTests(unittest.TestCase):
    def test_thirty_unique_perspectives(self):
        lib = common_library()
        self.assertTrue(validate_library(lib))
        self.assertEqual(sorted(lib['perspectives']), ['PER-%03d' % i for i in range(1, 31)])
        self.assertEqual(lib['perspectives']['PER-024']['name'], 'Reset')
        self.assertEqual(lib['perspectives']['PER-030']['name'], 'Clock/CDC')
        broken = common_library()
        broken['perspectives']['PER-002']['question'] = broken['perspectives']['PER-001']['question']
        with self.assertRaises(ValueError):
            validate_library(broken)

    def test_versioning_history_and_digest(self):
        lib = common_library()
        digest = library_digest(lib)
        renamed = change_perspective(lib, 'PER-024', '表記統一', name='Reset/復帰条件')
        self.assertEqual(renamed['perspectives']['PER-024']['revision'], 1)
        self.assertEqual(renamed['history'][-1]['change'], 'UPDATED')
        changed = change_perspective(lib, 'PER-024', '質問変更', question='Reset中の受理と解除時の動作は何か')
        self.assertEqual(changed['perspectives']['PER-024']['revision'], 2)
        self.assertNotEqual(library_digest(changed), digest)
        self.assertEqual(lib['perspectives']['PER-024']['revision'], 1)          # input untouched
        old = [result('OCC-0000', 'PER-024', rev=1)]
        self.assertEqual(stale_results(old, changed), old)
        with self.assertRaises(ValueError):
            change_perspective(lib, 'PER-024', '', question='x')
        with self.assertRaises(ValueError):
            add_perspective(lib, dict(perspectiveId='PER-001', name='別', question='別質問'), '重複')
        with self.assertRaises(ValueError):
            add_perspective(lib, dict(perspectiveId='PER-031', name='AI案', question='q'), 'AI', source='ai')
        added = add_perspective(lib, dict(perspectiveId='PER-031', name='追加', question='追加質問は何か', namespace='project'), '追加')
        self.assertEqual(expected_count(2, added), 62)
        cyc = common_library()
        cyc['perspectives']['PER-001']['dependsOn'] = ['PER-002']
        cyc['perspectives']['PER-002']['dependsOn'] = ['PER-001']
        with self.assertRaises(ValueError):
            validate_library(cyc)

    def test_disable_needs_approval_and_changes_obligations(self):
        lib = common_library()
        with self.assertRaises(ValueError):
            disable_perspective(lib, 'PER-030', '対象外IP', 'IP-A', '', 8420)
        off = disable_perspective(lib, 'PER-030', '対象外IP', 'IP-A', 'yn217', 8420)
        self.assertEqual(expected_count(8420, off), 8420 * 29)
        self.assertEqual(off['history'][-1]['impactedObligations'], 8420)
        self.assertEqual(lib['perspectives']['PER-030']['lifecycle'], 'ACTIVE')


class ObligationTests(unittest.TestCase):
    def test_8420_by_30_is_252600_and_paging_is_lazy(self):
        lib, occ = common_library(), occurrences(8420)
        self.assertEqual(expected_count(8420, lib), 252600)
        self.assertEqual(sum(1 for _ in iter_obligations('S', occ, lib)), 252600)
        page = page_obligations('S', occ, lib, cursor=252590, limit=100)
        self.assertEqual(len(page['items']), 10)
        self.assertIsNone(page['nextCursor'])
        self.assertEqual(page['items'][-1], ('S', 'OCC-8419', 'PER-030', 1))
        mid = page_obligations('S', occ, lib, cursor=31, limit=2)
        self.assertEqual((mid['items'][0], mid['nextCursor']), (('S', 'OCC-0001', 'PER-002', 1), 33))
        context = occ + [dict(occurrenceId='CTX', role='CONTEXT')]
        self.assertEqual(sum(1 for _ in iter_obligations('S', context, lib, 0, 60)), 60)
        self.assertEqual(sum(1 for _ in iter_obligations('S', context, lib)), 252600)   # context never adds obligations

    def test_unprocessed_difference_detects_one_missing_perspective(self):
        lib, occ = common_library(), occurrences(3)
        done = [k for k in iter_obligations('S', occ, lib) if k[1:3] != ('OCC-0001', 'PER-024')]
        self.assertEqual(list(unprocessed_obligations('S', occ, lib, done)), [('S', 'OCC-0001', 'PER-024', 1)])


class ResultTests(unittest.TestCase):
    def setUp(self):
        self.lib, self.occ = common_library(), occurrences(1)

    def full(self):
        return [result('OCC-0000', 'PER-%03d' % i) for i in range(1, 31)]

    def check(self, results, **kw):
        return check_results('S', self.occ, self.lib, results, **kw)

    def test_complete_set_is_accepted_and_one_missing_perspective_is_reported(self):
        self.assertEqual(self.check(self.full())['missing'], [])
        short = [r for r in self.full() if r['perspectiveId'] != 'PER-013']
        got = self.check(short)
        self.assertEqual(got['missing'], [('S', 'OCC-0000', 'PER-013', 1)])
        self.assertEqual(got['retryCandidates'], got['missing'])
        self.assertTrue(self.check([])['emptyOutput'])
        self.assertEqual(len(self.check([])['missing']), 30)

    def test_duplicates_unknown_truncated_and_attempts(self):
        base = self.full()
        got = self.check(base + [result('OCC-0000', 'PER-001')])
        self.assertEqual(got['duplicates'], [('S', 'OCC-0000', 'PER-001', 1)])
        self.assertNotIn(('S', 'OCC-0000', 'PER-001', 1), got['accepted'])
        got = self.check(base + [dict(result('OCC-0000', 'PER-001'), attempt=2)])
        self.assertEqual((got['duplicates'], got['superseded'], len(got['accepted'])), ([], 1, 30))
        got = self.check(base + [result('OCC-0000', 'PER-099'), result('OCC-9', 'PER-001'),
                                 dict(result('OCC-0000', 'PER-002'), contextOnly=True)])
        self.assertEqual(len(got['unknown']), 3)
        self.assertEqual(len(got['accepted']), 30)
        cut = [dict(r, processingState='PARTIAL') if r['perspectiveId'] == 'PER-005' else r for r in base]
        got = self.check(cut)
        self.assertEqual(got['invalid'][0]['errors'], ['truncated_or_incomplete'])
        self.assertIn(('S', 'OCC-0000', 'PER-005', 1), got['missing'])

    def test_old_revision_and_input_digest_do_not_count(self):
        base = self.full()
        base[0]['perspectiveRevision'] = 0
        self.assertEqual(len(self.check(base)['stale']), 1)
        self.assertEqual(len(self.check(base)['accepted']), 29)
        rows = [dict(r, inputDigest='old') for r in self.full()]
        got = self.check(rows, input_digests={'OCC-0000': 'new'})
        self.assertEqual((len(got['stale']), len(got['accepted'])), (30, 0))

    def test_reasons_and_evidence_are_mandatory(self):
        def errs(r, **kw):
            got = self.check([r], **kw)
            return got['invalid'][0]['errors'] if got['invalid'] else []
        self.assertEqual(errs(result('OCC-0000', 'PER-001', reason='')), ['reason_required'])
        na = result('OCC-0000', 'PER-030', disposition='NOT_APPLICABLE', reason='単一クロック', applicableScope='このIP')
        self.assertEqual(errs(na), [])
        self.assertEqual(errs(dict(na, applicableScope='')), ['not_applicable_scope_or_basis_invalid'])
        self.assertEqual(errs(dict(na, reasonKind='KEYWORD_ABSENCE')), ['not_applicable_scope_or_basis_invalid'])
        self.assertEqual(errs(result('OCC-0000', 'PER-024', disposition='EXTRACTED')), ['extracted_needs_requirement_and_evidence'])
        self.assertEqual(errs(extracted('OCC-0000', 'PER-024', 'REQ-DRAFT-001'), source_texts={'OCC-0000': TEXT}), [])
        self.assertEqual(errs(extracted('OCC-0000', 'PER-006', 'REQ-DRAFT-002', quote='Full時はWriteを拒否する。'),
                              source_texts={'OCC-0000': TEXT}), ['quote_not_in_source'])      # no invented Full rejection
        self.assertEqual(errs(result('OCC-0000', 'PER-016', disposition='UNCERTAIN')), ['uncertain_needs_reason_or_references'])
        self.assertEqual(errs(result('OCC-0000', 'PER-016', disposition='UNCERTAIN', unresolvedReferences=['表3'])), [])
        self.assertEqual(errs(result('OCC-0000', 'PER-017', disposition='CONFLICT')), ['conflict_needs_evidence'])
        self.assertEqual(errs(dict(result('OCC-0000', 'PER-001'), requirementRefs=['REQ-1'])), ['requirement_refs_on_non_extracted'])
        self.assertEqual(errs(dict(result('OCC-0000', 'PER-001'), disposition='MAYBE')), ['invalid_disposition'])


class FifoFixtureTests(unittest.TestCase):
    def test_reset_fixture_and_requirement_not_double_counted(self):
        lib, occ = common_library(), occurrences(1)
        rows = [result('OCC-0000', 'PER-%03d' % i) for i in range(1, 31)]
        by_id = {r['perspectiveId']: r for r in rows}
        by_id['PER-024'] = extracted('OCC-0000', 'PER-024', 'REQ-DRAFT-001')
        by_id['PER-006'] = extracted('OCC-0000', 'PER-006', 'REQ-DRAFT-002', quote='FIFOはFullでない場合にWrite要求を受理する。')
        by_id['PER-017'] = extracted('OCC-0000', 'PER-017', 'REQ-DRAFT-001')      # same requirement, second perspective
        for pid in ('PER-011', 'PER-016', 'PER-013', 'PER-022', 'PER-030'):
            by_id[pid] = result('OCC-0000', pid, disposition='UNCERTAIN', reason='この原文だけでは未確定',
                                unresolvedReferences=['関連章'])
        checked = check_results('S', occ, lib, list(by_id.values()), source_texts={'OCC-0000': TEXT})
        self.assertEqual(checked['invalid'], [])
        s = summarize('S', occ, lib, checked)
        self.assertEqual((s['expected'], s['processed'], s['complete']), (30, 30, True))
        self.assertEqual(s['byDisposition']['EXTRACTED'], 3)
        self.assertEqual(s['byDisposition']['UNCERTAIN'], 5)
        self.assertEqual(s['requirementCount'], 2)
        self.assertEqual(s['requirementPerspectives']['REQ-DRAFT-001'], ['PER-017', 'PER-024'])
        self.assertEqual(by_id['PER-006']['requirementRefs'], ['REQ-DRAFT-002'])
        self.assertNotIn('PER-007', {r['perspectiveId'] for r in rows if r['disposition'] == 'EXTRACTED'})


class SummaryTests(unittest.TestCase):
    def test_denominator_zero_provisional_exemptions_and_rounding(self):
        lib = common_library()
        zero = summarize('S', [], lib, check_results('S', [], lib, []))
        self.assertEqual((zero['expected'], zero['processingRate'], zero['complete']), (0, None, False))
        occ = occurrences(1000)
        rows = [result(o['occurrenceId'], 'PER-001') for o in occ]
        checked = check_results('S', occ, lib, rows)
        s = summarize('S', occ, lib, checked, exemptions=[dict(occurrenceId='OCC-0000', perspectiveId='PER-002', reason='r',
                                                                 approvedBy='yn217'),
                                                          dict(occurrenceId='OCC-0001', perspectiveId='PER-002', reason='',
                                                               approvedBy='yn217')])
        self.assertEqual((s['expected'], s['exempted']), (30000, 1))              # denominator is not shrunk
        self.assertEqual(s['perPerspective']['PER-001']['unprocessed'], 0)
        self.assertEqual(s['perPerspective']['PER-002']['unprocessed'], 1000)
        self.assertEqual(s['perPerspective']['PER-001']['noRequirementUnapproved'], 1000)
        self.assertEqual(s['processingRate'], 3.3)
        near = check_results('S', occurrences(1), lib, [result('OCC-0000', 'PER-%03d' % i) for i in range(1, 30)])
        self.assertEqual(summarize('S', occurrences(1), lib, near)['processingRate'], 96.6)   # 96.67 is not rounded up
        full = check_results('S', occurrences(1), lib, [result('OCC-0000', 'PER-%03d' % i) for i in range(1, 31)])
        self.assertFalse(summarize('S', occurrences(1), lib, full, provisional=True)['complete'])


if __name__ == '__main__':
    unittest.main()
