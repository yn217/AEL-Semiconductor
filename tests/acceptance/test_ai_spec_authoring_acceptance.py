"""Acceptance tests for docs/79 section 5 and 7.4 (AI-79-01..04, AUT-D01..D06).

Expected values come from the spec text, not from implementation output.
Harness behaviour that is not implemented yet fails explicitly (no skip/xfail).
Names required of the harness are listed in HARNESS_API.
"""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import ai_spec_authoring as a
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_ai_spec_authoring_model import plan, candidate, decision, draft

CHAPTERS = ('scope', 'interface', 'configuration', 'normal', 'state_resource',
            'interaction', 'reset_error', 'timing_performance', 'verification')

HARNESS_API = {
    'inventory_status': '(units) -> {complete: bool, pending: [ids]}; unfetched table/footnote/figure-caption => incomplete',
    'plan_completion': '(plan, chapter_results) -> {complete: bool}',
    'resume_run': '(state, interrupted_after) -> state; no target lost, ValueError if one is lost',
    'check_evidence': '(candidate, source_index) -> errors; missing ref or digest mismatch rejected',
    'chapter_applicability': '(plan) -> {chapterKey: {applicable: bool, reason: str}} for all 9 chapters',
    'regenerate_ids': '(source_units, existing_candidates) -> candidates with existing IDs kept',
    'check_interface_widths': '(chapter_drafts) -> diagnostics for cross-chapter width conflicts',
    'apply_source_diff': '(diff, approvals) -> {applied: bool}; unapproved diff must not be applied',
}


def need(name):
    fn = getattr(a, name, None)
    if fn is None:
        raise AssertionError(f'ai_spec_authoring.{name} not implemented: {HARNESS_API[name]}')
    return fn


class AI7901Incomplete(unittest.TestCase):
    def units(self, fetched_table):
        return [{'id': 'u1', 'kind': 'text', 'fetched': True},
                {'id': 'u2', 'kind': 'table', 'fetched': fetched_table},
                {'id': 'u3', 'kind': 'footnote', 'fetched': True}]

    def test_all_fetched_is_complete(self):
        r = need('inventory_status')(self.units(True))
        self.assertTrue(r['complete'])
        self.assertEqual(r['pending'], [])

    def test_unfetched_table_blocks_completion(self):
        r = need('inventory_status')(self.units(False))
        self.assertFalse(r['complete'])
        self.assertEqual(r['pending'], ['u2'])
        done = {k: {'state': 'approved', 'reviewActor': {'kind': 'designer', 'id': 'yn217'},
                    'items': {n: {'status': 'confirmed', 'sourceUnitRefs': ['u1']} for n in a.CHAPTER_TEMPLATE[k]}}
                for k in CHAPTERS}
        self.assertTrue(need('plan_completion')(plan(), done, source_units=self.units(True))['complete'])
        self.assertFalse(need('plan_completion')(plan(), done, source_units=self.units(False))['complete'])


class AI7902Resume(unittest.TestCase):
    def test_resume_keeps_all_targets(self):
        targets = ['T1', 'T2', 'T3', 'T4']
        state = {'targets': targets, 'done': ['T1', 'T2'], 'pending': ['T3', 'T4']}
        r = need('resume_run')(state, 'T2')
        self.assertEqual(sorted(set(r['done']) | set(r['pending'])), targets)
        self.assertEqual(sorted(r['pending']), ['T3', 'T4'])

    def test_lost_target_detected(self):
        state = {'targets': ['T1', 'T2', 'T3'], 'done': ['T1'], 'pending': ['T3']}
        with self.assertRaises(ValueError):
            need('resume_run')(state, 'T1')


class AI7903Evidence(unittest.TestCase):
    index = {'u1': {'digest': 'sha-1'}}

    def test_valid_evidence_accepted(self):
        c = candidate()
        c['sourceDigests'] = {'u1': 'sha-1'}
        self.assertEqual(need('check_evidence')(c, self.index), [])

    def test_missing_source_rejected(self):
        c = candidate()
        c['sourceRefs'] = ['u-missing']
        self.assertTrue(need('check_evidence')(c, self.index))

    def test_digest_mismatch_rejected(self):
        c = candidate()
        c['sourceDigests'] = {'u1': 'sha-OLD'}
        self.assertTrue(need('check_evidence')(c, self.index))

    def test_extraction_without_citation_rejected_by_model(self):
        c = candidate()
        self.assertEqual(a.validate_requirement_candidate(c), [])
        c['sourceRefs'] = []
        self.assertTrue(a.validate_requirement_candidate(c))

    def test_snapshot_mismatch_rejected_by_model(self):
        self.assertEqual(a.plan_mismatches(plan(), snapshot_id='s', profile_id='default'), [])
        self.assertTrue(a.plan_mismatches(plan(), snapshot_id='other', profile_id='default'))


class AI7904NoAutoApprove(unittest.TestCase):
    def test_designer_can_decide(self):
        r = a.transition_decision(decision('proposed'), 'decided', actor={'kind': 'designer', 'id': 'u'})
        self.assertEqual(r['status'], 'decided')

    def test_ai_cannot_decide(self):
        for actor in (None, {'kind': 'ai', 'id': 'model'}):
            with self.assertRaises(ValueError):
                a.transition_decision(decision('proposed'), 'decided', actor=actor)

    def test_incomplete_plan_when_chapters_only_drafted(self):
        drafted = {k: {'state': 'draft'} for k in CHAPTERS}
        self.assertFalse(need('plan_completion')(plan(), drafted)['complete'])

    def test_plan_complete_when_all_chapters_approved_by_designer(self):
        approved = {k: {'state': 'approved', 'reviewActor': {'kind': 'designer', 'id': 'yn217'},
                        'items': {n: {'status': 'confirmed', 'sourceUnitRefs': ['u1']} for n in a.CHAPTER_TEMPLATE[k]}}
                    for k in CHAPTERS}
        units = [{'id': 'u1', 'fetched': True, 'digest': 'h', 'snapshotId': 's', 'profileId': 'default'}]
        self.assertTrue(need('plan_completion')(plan(), approved, source_units=units)['complete'])

    def test_plan_incomplete_when_approved_chapter_has_unjudged_items(self):
        approved = {k: {'state': 'approved', 'reviewActor': {'kind': 'designer', 'id': 'yn217'}} for k in CHAPTERS}
        units = [{'id': 'u1', 'fetched': True, 'digest': 'h', 'snapshotId': 's', 'profileId': 'default'}]
        self.assertFalse(need('plan_completion')(plan(), approved, source_units=units)['complete'])

    def test_plan_incomplete_when_chapters_approved_by_ai(self):
        approved = {k: {'state': 'approved', 'reviewActor': {'kind': 'ai', 'id': 'model'}} for k in CHAPTERS}
        units = [{'id': 'u1', 'fetched': True, 'digest': 'h', 'snapshotId': 's', 'profileId': 'default'}]
        self.assertFalse(need('plan_completion')(plan(), approved, source_units=units)['complete'])


class AUTD01Chapters(unittest.TestCase):
    def test_all_nine_chapters_have_judgement(self):
        r = need('chapter_applicability')(plan())
        self.assertEqual(sorted(r), sorted(CHAPTERS))
        for k, v in r.items():
            self.assertIsInstance(v['applicable'], bool, k)
            if not v['applicable']:
                self.assertTrue(v['reason'].strip(), k)

    def test_not_applicable_chapter_records_reason(self):
        p = dict(plan(), chapterApplicability={'interface': {'applicable': False, 'reason': '単独IP'}})
        self.assertEqual(need('chapter_applicability')(p)['interface'],
                         {'applicable': False, 'reason': '単独IP'})

    def test_not_applicable_without_reason_rejected(self):
        p = dict(plan(), chapterApplicability={'interface': {'applicable': False, 'reason': ' '}})
        with self.assertRaises(ValueError):
            need('chapter_applicability')(p)


class AUTD02Figure(unittest.TestCase):
    def test_unfetched_figure_caption_incomplete(self):
        units = [{'id': 'u1', 'kind': 'text', 'fetched': True},
                 {'id': 'f1', 'kind': 'figure_caption', 'fetched': False}]
        r = need('inventory_status')(units)
        self.assertFalse(r['complete'])
        self.assertIn('f1', r['pending'])
        units[1]['fetched'] = True
        self.assertTrue(need('inventory_status')(units)['complete'])


class AUTD03NoAutoDecide(unittest.TestCase):
    def test_design_proposal_value_not_confirmed(self):
        c = candidate('design_proposal')
        self.assertEqual(a.validate_requirement_candidate(c), [])
        c['timing'] = {'state': 'stated', 'value': '1 cycle'}
        self.assertTrue(any('timing' in e for e in a.validate_requirement_candidate(c)))

    def test_proposal_without_designer_stays_undecided(self):
        with self.assertRaises(ValueError):
            a.transition_decision(decision('open'), 'decided')


class AUTD04Regeneration(unittest.TestCase):
    def test_same_source_keeps_ids(self):
        units = [{'id': 'u1', 'text': 'write when not full'}, {'id': 'u2', 'text': 'read when not empty'}]
        first = need('regenerate_ids')(units, [])
        again = need('regenerate_ids')(units, first)
        self.assertEqual([c['id'] for c in first], [c['id'] for c in again])
        self.assertEqual(len({c['id'] for c in again}), len(again))

    def test_new_unit_gets_unused_id(self):
        first = need('regenerate_ids')([{'id': 'u1', 'text': 'x'}], [])
        more = need('regenerate_ids')([{'id': 'u1', 'text': 'x'}, {'id': 'u9', 'text': 'z'}], first)
        ids = [c['id'] for c in more]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn(first[0]['id'], ids)

    def test_duplicate_unit_or_ambiguous_existing_rejected(self):
        with self.assertRaises(ValueError):
            need('regenerate_ids')([{'id': 'u1', 'text': 'x'}, {'id': 'u1', 'text': 'y'}], [])
        ambiguous = [{'id': 'CAND-001', 'sourceUnitId': 'u1', 'text': 'x'},
                     {'id': 'CAND-001', 'sourceUnitId': 'u2', 'text': 'y'}]
        with self.assertRaises(ValueError):
            need('regenerate_ids')([{'id': 'u1', 'text': 'x'}], ambiguous)


class AUTD05Widths(unittest.TestCase):
    def chapter(self, width):
        return {'chapterKey': 'interface', 'signals': [{'name': 'data', 'width': width}]}

    def test_same_width_no_diagnostic(self):
        self.assertEqual(need('check_interface_widths')([self.chapter(8), self.chapter(8)]), [])

    def test_conflicting_width_diagnosed(self):
        diags = need('check_interface_widths')([self.chapter(8), self.chapter(16)])
        self.assertTrue(diags)
        self.assertIn('data', str(diags))


class AUTD06NoUnapprovedApply(unittest.TestCase):
    def test_base_pair_required_for_existing_change(self):
        d = draft()
        d['baseArtifactRef'] = 'art1'
        self.assertTrue(a.validate_chapter_draft(d))
        d['baseDigest'] = 'sha'
        self.assertEqual(a.validate_chapter_draft(d), [])

    def test_unapproved_diff_not_applied(self):
        diff = {'id': 'df1', 'baseDigest': 'sha', 'changes': ['c']}
        self.assertFalse(need('apply_source_diff')(diff, approvals=[])['applied'])

    def test_approved_diff_applied(self):
        diff = {'id': 'df1', 'baseDigest': 'sha', 'changes': ['c']}
        ap = [{'diffId': 'df1', 'baseDigest': 'sha', 'diffDigest': a.diff_digest(diff),
               'actor': {'kind': 'designer', 'id': 'u'}}]
        self.assertTrue(need('apply_source_diff')(diff, approvals=ap)['applied'])


if __name__ == '__main__':
    unittest.main()
