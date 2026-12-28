from pathlib import Path
import copy
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import ai_spec_authoring as a
import model_loader


def plan():
    return {'id': 'p1', 'revision': 1, 'snapshotId': 's', 'profileId': 'default', 'componentRef': 'c',
            'sourceManifestRef': 'm', 'chapterTemplateVersion': a.TEMPLATE_VERSION, 'terminologyDigest': 'd', 'taskRefs': ['t']}


def candidate(origin='source_extraction'):
    state = 'stated' if origin == 'source_extraction' else 'proposed'
    c = {'id': 'r1', 'origin': origin, 'sourceRefs': ['u1'] if origin == 'source_extraction' else []}
    for k in a.CANDIDATE_FIELDS:
        c[k] = {'state': state, 'value': 'x'}
    return c


def decision(status='open'):
    return {'id': 'd1', 'question': 'q', 'alternatives': ['a', 'b'], 'affectedRequirementRefs': [],
            'affectedCaseRefs': [], 'status': status}


def draft():
    return {'id': 'ch1', 'chapterKey': 'scope', 'sections': [], 'requirementCandidates': [candidate()],
            'decisions': [decision()], 'unresolvedRefs': [], 'sourceUnitRefs': ['u1'], 'reviewState': 'draft'}


class AuthoringModelTests(unittest.TestCase):
    def test_chapter_citations_must_exist_in_pinned_inventory(self):
        units = [dict(id="u1", fetched=True, digest="h", snapshotId="s", profileId="default")]
        chapter = dict(draft(), sourceUnitRefs=["invented"], requirementCandidates=[], decisions=[])
        result = a.evaluate_harness(plan(), units, [chapter], snapshot_id="s", profile_id="default")
        self.assertEqual(result["state"], "blocked")
        self.assertTrue(any("invented not in inventory" in e for e in result["diagnostics"]))

    def test_valid_objects(self):
        self.assertEqual(a.validate_plan(plan()), [])
        self.assertEqual(a.validate_chapter_draft(draft()), [])
        d = draft()
        d['requirementCandidates'] = [candidate('design_proposal')]
        self.assertEqual(a.validate_chapter_draft(d), [])

    def test_plan_errors_and_mismatch(self):
        p = plan()
        del p['profileId']
        p['revision'] = 0
        self.assertEqual(len(a.validate_plan(p)), 2)
        self.assertEqual(a.plan_mismatches(plan(), snapshot_id='s', profile_id='default'), [])
        self.assertEqual(len(a.plan_mismatches(plan(), snapshot_id='s2', profile_id='other')), 2)

    def test_extraction_needs_source(self):
        c = candidate()
        c['sourceRefs'] = []
        self.assertTrue(a.validate_requirement_candidate(c))

    def test_design_proposal_cannot_confirm(self):
        c = candidate('design_proposal')
        c['timing'] = {'state': 'stated', 'value': '1 cycle'}
        self.assertTrue(any('timing' in e for e in a.validate_requirement_candidate(c)))

    def test_unknown_carries_no_value_and_missing_field_rejected(self):
        c = candidate()
        c['trigger'] = {'state': 'unknown'}
        self.assertEqual(a.validate_requirement_candidate(c), [])
        c['trigger'] = {'state': 'unknown', 'value': 'guess'}
        self.assertTrue(a.validate_requirement_candidate(c))
        del c['trigger']
        self.assertTrue(a.validate_requirement_candidate(c))

    def test_draft_base_pair_and_review_state(self):
        d = draft()
        d['baseArtifactRef'] = 'x'
        self.assertTrue(a.validate_chapter_draft(d))
        d = draft()
        d['reviewState'] = 'done'
        self.assertTrue(a.validate_chapter_draft(d))

    def test_decided_requires_designer(self):
        d = decision()
        for actor in (None, {'kind': 'ai', 'id': 'm'}, {'kind': 'designer', 'id': ''}):
            with self.assertRaises(ValueError):
                a.transition_decision(d, 'decided', actor=actor)
        done = a.transition_decision(d, 'decided', actor={'kind': 'designer', 'id': 'yn217'}, rationale='r')
        self.assertEqual(done['status'], 'decided')
        self.assertEqual(a.validate_decision(done), [])
        self.assertEqual(d['status'], 'open')

    def test_decided_is_terminal_and_direct_decided_rejected_by_validation(self):
        done = decision('decided')
        done['decisionActor'] = {'kind': 'designer', 'id': 'u'}
        with self.assertRaises(ValueError):
            a.transition_decision(done, 'open')
        self.assertTrue(a.validate_decision(decision('decided')))
        self.assertEqual(a.transition_decision(decision(), 'proposed')['status'], 'proposed')
        with self.assertRaises(ValueError):
            a.transition_decision(decision(), 'bogus')

    def test_nested_errors_reported(self):
        d = draft()
        d['decisions'][0] = copy.deepcopy(decision('decided'))
        self.assertTrue(any('decisions[0]' in e for e in a.validate_chapter_draft(d)))

    def test_harness_blocks_missing_inventory_and_wrong_versions(self):
        drafts = [dict(draft(), id='D-' + key, chapterKey=key, requirementCandidates=[], decisions=[])
                  for key in a.CHAPTER_TEMPLATE]
        units = [dict(id='u1', fetched=True, digest='h', snapshotId='s', profileId='default')]
        result = a.evaluate_harness(plan(), units, drafts, snapshot_id='s', profile_id='default')
        self.assertEqual((result['state'], result['published']), ('awaiting_review', False))
        units[0]['fetched'] = False
        result = a.evaluate_harness(plan(), units, drafts, snapshot_id='other', profile_id='default')
        self.assertEqual(result['state'], 'blocked')
        self.assertEqual(result['inventory']['pending'], ['u1'])
        self.assertTrue(result['diagnostics'])

    def test_harness_blocks_undefined_chapter_template_version(self):
        units = [dict(id='u1', fetched=True, digest='h', snapshotId='s', profileId='default')]
        drafts = [dict(draft(), id='D-scope', chapterKey='scope', requirementCandidates=[], decisions=[])]
        result = a.evaluate_harness(dict(plan(), chapterTemplateVersion='v1'), units, drafts,
                                    snapshot_id='s', profile_id='default')
        self.assertEqual(result['state'], 'blocked')
        self.assertTrue(any('chapterTemplateVersion' in e for e in result['diagnostics']))

    def test_harness_reports_unjudged_and_blocks_invalid_items(self):
        units = [dict(id='u1', fetched=True, digest='h', snapshotId='s', profileId='default')]
        drafts = [dict(draft(), id='D-scope', chapterKey='scope', requirementCandidates=[], decisions=[])]
        result = a.evaluate_harness(plan(), units, drafts, snapshot_id='s', profile_id='default')
        self.assertIn('scope', result['unjudgedChapters'])
        bad = copy.deepcopy(drafts)
        bad[0]['items'] = {'前提': {'status': 'confirmed'}}
        result = a.evaluate_harness(plan(), units, bad, snapshot_id='s', profile_id='default')
        self.assertEqual(result['state'], 'blocked')
        self.assertIn('scope', result['diagnostics'][-1])

    def test_duplicate_candidate_ids_rejected(self):
        d = draft()
        d['requirementCandidates'] = [candidate(), candidate()]
        self.assertIn('draft.requirementCandidates: duplicate ids', a.validate_chapter_draft(d))

    def test_harness_blocks_source_unit_from_other_profile(self):
        units = [dict(id='u1', fetched=True, digest='h', snapshotId='s', profileId='other')]
        drafts = [dict(draft(), id='D-scope', chapterKey='scope', requirementCandidates=[], decisions=[])]
        result = a.evaluate_harness(plan(), units, drafts, snapshot_id='s', profile_id='default')
        self.assertEqual(result['state'], 'blocked')
        self.assertTrue(any('snapshot/profile mismatch' in e for e in result['diagnostics']))

    def test_contract_candidate_change_is_base_digest_diff(self):
        approved = {'r1': candidate()}
        changed = dict(candidate(), statement={'state': 'stated', 'value': 'y'})
        r = a.regenerate(approved, [changed, dict(candidate(), id='r2')])
        self.assertEqual(r['approved'], approved)
        self.assertEqual([c['id'] for c in r['newCandidates']], ['r2'])
        change = r['changeProposals'][0]
        self.assertIn('proposedFields', change)
        designer = {'kind': 'designer', 'id': 'yn217'}
        with self.assertRaises(ValueError):
            a.apply_change(approved, dict(change, baseDigest='stale'), designer)
        self.assertEqual(a.apply_change(approved, change, designer)['r1']['statement']['value'], 'y')
        with self.assertRaises(ValueError):
            a.regenerate({'r1': {'id': 'r1', 'text': 'a'}}, [candidate()])

    def test_undefined_value_must_be_unknown_tbd(self):
        units = [dict(id='u1', fetched=True, digest='h', snapshotId='s', profileId='default')]
        cand = dict(candidate(), sourceDigests={'u1': 'h'})
        for key in a.CANDIDATE_FIELDS:
            cand[key] = {'state': 'stated', 'value': 'valid output'}
        cand['condition'] = {'state': 'stated', 'value': 'out is X'}
        drafts = [dict(draft(), id='D-scope', chapterKey='scope', requirementCandidates=[cand], decisions=[])]
        result = a.evaluate_harness(plan(), units, drafts, snapshot_id='s', profile_id='default')
        self.assertEqual(result['state'], 'blocked')
        self.assertTrue(any('undefined X/Z' in e for e in result['diagnostics']))
        cand['condition'] = {'state': 'unknown'}
        result = a.evaluate_harness(plan(), units, drafts, snapshot_id='s', profile_id='default')
        self.assertFalse(any('undefined X/Z' in e for e in result['diagnostics']))

    def test_harness_stops_before_independent_review(self):
        units = [dict(id='u1', fetched=True, digest='h', snapshotId='s', profileId='default')]
        drafts = [dict(draft(), id='D-' + key, chapterKey=key, requirementCandidates=[], decisions=[])
                  for key in a.CHAPTER_TEMPLATE]
        result = a.evaluate_harness(plan(), units, drafts, snapshot_id='s', profile_id='default')
        self.assertEqual(result['pipeline'], {'completed': list(a.STAGES[:7]), 'pendingStage': 'independent_review'})
        self.assertEqual((result['state'], result['published']), ('awaiting_review', False))

    def _reviewed_run(self, reviews=None, references=None):
        units = [dict(id='u1', fetched=True, digest='h', snapshotId='s', profileId='default')]
        drafts = [dict(draft(), id='D-' + key, chapterKey=key, requirementCandidates=[], decisions=[])
                  for key in a.CHAPTER_TEMPLATE]
        accepted = {key: {'state': 'awaiting_human_review', 'missingReviewers': [], 'autoApproved': False}
                    for key in a.CHAPTER_TEMPLATE}
        return a.evaluate_harness(plan(), units, drafts, snapshot_id='s', profile_id='default',
                                  reviews=accepted if reviews is None else reviews, references=references)

    def test_harness_reaches_human_review_after_accepted_independent_reviews(self):
        result = self._reviewed_run()
        self.assertEqual(result['pipeline'], {'completed': list(a.STAGES[:9]), 'pendingStage': 'human_review'})
        self.assertEqual((result['state'], result['published'], result['diagnostics']), ('awaiting_review', False, []))

    def test_partial_independent_review_stays_pending(self):
        reviews = {key: {'state': 'partial', 'missingReviewers': ['B'], 'autoApproved': False}
                   for key in a.CHAPTER_TEMPLATE}
        result = self._reviewed_run(reviews)
        self.assertEqual(result['pipeline']['pendingStage'], 'independent_review')
        self.assertEqual((result['state'], result['diagnostics']), ('awaiting_review', []))

    def test_auto_approved_review_and_cyclic_reference_block_harness(self):
        reviews = {key: {'state': 'awaiting_human_review', 'missingReviewers': [], 'autoApproved': True}
                   for key in a.CHAPTER_TEMPLATE}
        result = self._reviewed_run(reviews)
        self.assertEqual(result['state'], 'blocked')
        self.assertTrue(any('independent review state' in e for e in result['diagnostics']))
        result = self._reviewed_run(references={'scope': ['interface'], 'interface': ['scope']})
        self.assertEqual(result['state'], 'blocked')
        self.assertTrue(any('cyclic chapter reference' in e for e in result['diagnostics']))

    def test_duplicate_chapter_draft_blocks_harness(self):
        units = [dict(id='u1', fetched=True, digest='h', snapshotId='s', profileId='default')]
        first = dict(draft(), id='D-scope', chapterKey='scope', requirementCandidates=[], decisions=[])
        result = a.evaluate_harness(plan(), units, [first, dict(first, id='D-scope-2')],
                                    snapshot_id='s', profile_id='default')
        self.assertEqual(result['state'], 'blocked')
        self.assertIn('unknown or duplicate chapter: scope', result['diagnostics'])

    def test_diff_approval_is_bound_to_content_and_base(self):
        diff = dict(id='d', baseDigest='base', changes=['a'])
        approval = dict(diffId='d', baseDigest='base', diffDigest=a.diff_digest(diff),
                        actor=dict(kind='designer', id='person'))
        self.assertTrue(a.apply_source_diff(diff, [approval])['applied'])
        self.assertFalse(a.apply_source_diff(dict(diff, changes=['b']), [approval])['applied'])


class AuthoringCandidateLoaderTests(unittest.TestCase):
    def test_loads_valid_plan_and_chapter_draft(self):
        self.assertEqual(model_loader.load_ai_spec_authoring_candidate(plan(), 'AuthoringPlan',
                                                                       snapshot_id='s', profile_id='default'), plan())
        self.assertEqual(model_loader.load_ai_spec_authoring_candidate(draft(), 'ChapterDraft')['chapterKey'], 'scope')

    def test_schema_rejects_unknown_field_and_unknown_type(self):
        extra = dict(plan(), extra='x')
        with self.assertRaises(ValueError):
            model_loader.load_ai_spec_authoring_candidate(extra, 'AuthoringPlan')
        with self.assertRaises(ValueError):
            model_loader.load_ai_spec_authoring_candidate(plan(), 'NoSuchType')

    def test_semantic_rule_rejects_decided_without_designer(self):
        with self.assertRaises(ValueError):
            model_loader.load_ai_spec_authoring_candidate(decision('decided'), 'DecisionItem')

    def test_plan_snapshot_or_profile_mismatch_rejected(self):
        with self.assertRaises(ValueError):
            model_loader.load_ai_spec_authoring_candidate(plan(), 'AuthoringPlan', snapshot_id='other', profile_id='default')


if __name__ == '__main__':
    unittest.main()
