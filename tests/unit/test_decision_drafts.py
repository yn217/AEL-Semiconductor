import copy
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import decision_drafts as drafts
from combination_preview import decision_page


class DecisionDraftTests(unittest.TestCase):
    def test_partition_meaning_change_invalidates_only_intersecting_approvals(self):
        initial = drafts.load(self.model)
        before = initial['table']
        after = copy.deepcopy(before)
        axis = next(a for a in after['axes'] if a['id'] == 'occ')
        next(p for p in axis['partitions'] if p['id'] == 'full')['predicateText'] = 'occupancy >= depth'
        full = next(r for r in before['rules'] if r['selector'].get('occ') == ['full'])
        empty = next(r for r in before['rules'] if r['selector'].get('occ') == ['empty'])
        impact = drafts._approval_impact(before, after, [full['id'], empty['id']])
        self.assertEqual(impact['coverageChangedRules'], [full['id']])
        self.assertTrue(impact['domainOrOutputsChanged'])

    def test_conflicting_candidate_marks_overlapping_base_approval(self):
        initial = drafts.load(self.model)
        table = copy.deepcopy(initial['table'])
        original = next(r for r in table['rules'] if r['id'] == 'RESET')
        self._approve([original['id']])
        conflict = copy.deepcopy(original)
        conflict['id'] = 'RESET-ALT'
        conflict['expectations']['wr_accept']['value']['value'] = '1'
        table['rules'].append(conflict)
        drafts.save(self.model, expected_snapshot='snapshot', expected_digest=initial['baseDigest'],
                    expected_revision=0, table=table, reason='Review conflicting reset rule')
        impact = drafts.diff(self.model, 1)['approvalImpact']
        self.assertEqual(impact['overlappingRules'], ['RESET'])
        self.assertTrue(impact['overlapAnalysisComplete'])
        import decision_rule_review as review
        _, key = review.scope(self.model)
        self.assertNotIn('RESET-ALT', review.current(self.model, key))

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        (root / 'analysis').mkdir()
        self.file = root / 'analysis/decision-table-preview.json'
        shutil.copyfile(ROOT / 'examples/sync_fifo/analysis/decision-table-preview.json', self.file)
        table = json.loads(self.file.read_text(encoding='utf8'))
        anchors = {a for rule in table['rules'] for a in rule['sourceAnchorRefs'] + rule['priorityAnchorRefs']}
        anchors.update(a for rule in table['rules'] for value in rule['expectations'].values()
                       for a in value['sourceAnchorRefs'])
        self.model = SimpleNamespace(root=root, profile='default', snapshot_id='snapshot',
                                     resolved=anchors, records={a: {'kind': 'Anchor'} for a in anchors})

    def test_lost_save_response_replays_only_identical_revision(self):
        initial = drafts.load(self.model)
        args = dict(expected_snapshot='snapshot', expected_digest=initial['baseDigest'],
                    expected_revision=0, table=initial['table'], reason='Review')
        first = drafts.save(self.model, **args)
        self.assertEqual(drafts.save(self.model, **args), first)
        with self.assertRaises(drafts.DecisionDraftConflict):
            drafts.save(self.model, **dict(args, reason='Different'))
        drafts.save(self.model, **dict(args, expected_revision=1, reason='Second'))
        with self.assertRaises(drafts.DecisionDraftConflict):
            drafts.save(self.model, **args)

    def test_saved_diff_reports_new_coordinates_and_changed_rules(self):
        initial = drafts.load(self.model)
        table = copy.deepcopy(initial['table'])
        table['title'] = 'Revised FIFO'
        table['axes'][0]['partitions'].append({'id': 'extra'})
        table['rules'][0]['priority'] = 5
        drafts.save(self.model, expected_snapshot='snapshot', expected_digest=initial['baseDigest'],
                    expected_revision=0, table=table, reason='Add partition')
        result = drafts.diff(self.model, 1)
        self.assertGreater(int(result['newCoordinates']['count']), 0)
        self.assertEqual(result['removedCoordinates']['count'], '0')
        self.assertEqual(result['changes']['rules']['changed']['count'], 1)
        self.assertEqual(result['baseApprovals']['count'], 0)
        self.assertEqual(result['titleChange']['after'], 'Revised FIFO')
        self.assertTrue(result['approvalImpact']['domainOrOutputsChanged'])
        with self.assertRaises(drafts.DecisionDraftConflict):
            drafts.diff(self.model, 2)

    def test_axis_edit_reports_new_rows_and_affected_old_approvals(self):
        import decision_rule_review as review
        self._mark_spec_basis()
        initial = drafts.load(self.model)
        _, key = review.scope(self.model)
        rules = initial['table']['rules']
        scoped = next(r for r in rules if set(r['selector']) == {'rst', 'occ', 'wr', 'rd'})
        loose = next(r for r in rules if 'wr' not in r['selector'])
        for rule in (scoped, loose):
            review.submit(self.model, dict(snapshotId='snapshot', previewDigest=key[-1], draftRevision=0,
                                           ruleId=rule['id'], revision=0, decision='approved',
                                           reviewer='r', reason='ok'))
        table = copy.deepcopy(initial['table'])
        table['axes'][2]['partitions'].append({'id': 'burst'})
        drafts.save(self.model, expected_snapshot='snapshot', expected_digest=initial['baseDigest'],
                    expected_revision=0, table=table, reason='Add wr partition')
        result = drafts.diff(self.model, 1)
        self.assertEqual(result['baseApprovals']['count'], 2)
        self.assertEqual(result['newCoordinates']['count'], str(2 * 3 * 1 * 2))
        self.assertEqual(result['changes']['rules']['changed']['count'], 0)
        impact = result['approvalImpact']
        self.assertEqual(impact['changedRules'], [])
        self.assertEqual(impact['coverageChangedRules'], [loose['id']])
        self.assertTrue(impact['domainOrOutputsChanged'])

    def test_previous_candidate_approval_changed_in_next_revision_is_reported(self):
        initial = drafts.load(self.model)
        target = next(r for r in initial['table']['rules'] if r['selector'])
        table = copy.deepcopy(initial['table'])
        next(r for r in table['rules'] if r['id'] == target['id'])['priority'] = 7
        args = dict(expected_snapshot='snapshot', expected_digest=initial['baseDigest'], reason='Reprioritize')
        drafts.save(self.model, expected_revision=0, table=table, **args)
        self._approve_draft(target['id'], 1)
        edited = copy.deepcopy(table)
        next(r for r in edited['rules'] if r['id'] == target['id'])['priority'] = 9
        drafts.save(self.model, expected_revision=1, table=edited, **args)
        previous = drafts.diff(self.model, 2)['previousVersion']
        self.assertEqual(previous['approvals'], dict(count=1, ids=[target['id']]))
        self.assertEqual(previous['approvalImpact']['changedRules'], [target['id']])

    def test_previous_candidate_approval_unchanged_in_next_revision_is_not_reported(self):
        initial = drafts.load(self.model)
        target = next(r for r in initial['table']['rules'] if r['selector'])
        table = copy.deepcopy(initial['table'])
        table['title'] = 'Draft one'
        args = dict(expected_snapshot='snapshot', expected_digest=initial['baseDigest'], reason='Retitle')
        drafts.save(self.model, expected_revision=0, table=table, **args)
        self._approve_draft(target['id'], 1)
        edited = copy.deepcopy(table)
        edited['title'] = 'Draft two'
        drafts.save(self.model, expected_revision=1, table=edited, **args)
        previous = drafts.diff(self.model, 2)['previousVersion']
        self.assertEqual(previous['approvals']['count'], 1)
        self.assertEqual(previous['approvalImpact']['changedRules'], [])

    def test_reverting_axis_in_later_revision_shows_previous_candidate_diff(self):
        initial = drafts.load(self.model)
        changed = copy.deepcopy(initial['table'])
        changed['axes'][0]['partitions'].append({'id': 'extra'})
        args = dict(expected_snapshot='snapshot', expected_digest=initial['baseDigest'], reason='Edit axis')
        drafts.save(self.model, expected_revision=0, table=changed, **args)
        drafts.save(self.model, expected_revision=1, table=initial['table'], **args)
        result = drafts.diff(self.model, 2)
        self.assertEqual(result['newCoordinates']['count'], '0')
        self.assertEqual(result['removedCoordinates']['count'], '0')
        previous = result['previousVersion']
        self.assertEqual((previous['fromRevision'], previous['toRevision']), (1, 2))
        self.assertGreater(int(previous['removedCoordinates']['count']), 0)
        self.assertEqual(previous['changes']['axes']['changed']['ids'], [changed['axes'][0]['id']])
        self.assertEqual(drafts.load(self.model)['revision'], 2)

    def _mark_spec_basis(self):
        self.model.anchor_spans = {a: dict(startLine=1, startColumn=1, endLine=1, endColumn=2)
                                   for a in self.model.resolved}
        self.model.records = {a: {'kind': 'Anchor', 'artifact': 'A'} for a in self.model.resolved}
        self.model.records['A'] = {'kind': 'Artifact', 'artifactKind': 'spec'}

    def _approve(self, rule_ids):
        import decision_rule_review as review
        self._mark_spec_basis()
        _, key = review.scope(self.model)
        for rule_id in rule_ids:
            review.submit(self.model, dict(snapshotId='snapshot', previewDigest=key[-1], draftRevision=0,
                                           ruleId=rule_id, revision=0, decision='approved',
                                           reviewer='r', reason='ok'))

    def _approve_draft(self, rule_id, revision):
        import decision_rule_review as review
        self._mark_spec_basis()
        _, key = review.scope(self.model, revision)
        review.submit(self.model, dict(snapshotId='snapshot', previewDigest=key[-1], draftRevision=revision,
                                       ruleId=rule_id, revision=0, decision='approved',
                                       reviewer='r', reason='ok'))

    def _ids(self, table):
        from decision_table import DecisionTablePreview
        return {row['id'] for row in DecisionTablePreview(table).page(0, 100)['rows']}

    def test_renamed_partition_moves_its_rows_and_affects_approved_rule(self):
        initial = drafts.load(self.model)
        table = copy.deepcopy(initial['table'])
        occ = next(a for a in table['axes'] if a['id'] == 'occ')
        next(p for p in occ['partitions'] if p['id'] == 'full')['id'] = 'saturated'
        for rule in table['rules']:
            if 'full' in rule['selector'].get('occ', []):
                rule['selector']['occ'] = ['saturated' if v == 'full' else v for v in rule['selector']['occ']]
        affected = [r['id'] for r in table['rules'] if 'saturated' in r['selector'].get('occ', [])]
        loose = next(r for r in table['rules'] if 'occ' not in r['selector'])
        self._approve([affected[0], loose['id']])
        drafts.save(self.model, expected_snapshot='snapshot', expected_digest=initial['baseDigest'],
                    expected_revision=0, table=table, reason='Rename partition')
        result = drafts.diff(self.model, 1)
        self.assertEqual(result['newCoordinates']['count'], '8')
        self.assertEqual(result['removedCoordinates']['count'], '8')
        self.assertEqual(len(self._ids(initial['table']) - self._ids(table)), 8)
        self.assertEqual(len(self._ids(table) - self._ids(initial['table'])), 8)
        self.assertEqual(result['changes']['rules']['changed']['count'], len(affected))
        self.assertEqual(result['baseApprovals']['count'], 2)
        self.assertEqual(result['approvalImpact']['changedRules'], [affected[0]])
        self.assertEqual(result['approvalImpact']['coverageChangedRules'], [loose['id']])

    def test_removed_partition_with_its_rules_keeps_remaining_row_ids(self):
        initial = drafts.load(self.model)
        table = copy.deepcopy(initial['table'])
        occ = next(a for a in table['axes'] if a['id'] == 'occ')
        occ['partitions'] = [p for p in occ['partitions'] if p['id'] != 'full']
        dropped = [r for r in table['rules'] if 'full' in r['selector'].get('occ', [])]
        table['rules'] = [r for r in table['rules'] if r not in dropped]
        self._approve([dropped[0]['id']])
        drafts.save(self.model, expected_snapshot='snapshot', expected_digest=initial['baseDigest'],
                    expected_revision=0, table=table, reason='Remove partition')
        result = drafts.diff(self.model, 1)
        self.assertEqual(result['newCoordinates']['count'], '0')
        self.assertEqual(result['removedCoordinates']['count'], '8')
        self.assertEqual(result['changes']['rules']['removed']['count'], len(dropped))
        self.assertEqual(result['approvalImpact']['changedRules'], [dropped[0]['id']])
        self.assertTrue(self._ids(table) < self._ids(initial['table']))

    def test_removing_partition_used_by_rule_is_rejected(self):
        initial = drafts.load(self.model)
        table = copy.deepcopy(initial['table'])
        occ = next(a for a in table['axes'] if a['id'] == 'occ')
        used = next(v for rule in table['rules'] for v in rule['selector'].get('occ', []))
        occ['partitions'] = [p for p in occ['partitions'] if p['id'] != used]
        with self.assertRaises(ValueError):
            drafts.validate(self.model, table, initial['table'])

    def test_changed_approved_rule_is_reported_for_rereview(self):
        initial = drafts.load(self.model)
        target = next(r for r in initial['table']['rules'] if r['selector'])
        self._approve([target['id']])
        table = copy.deepcopy(initial['table'])
        next(r for r in table['rules'] if r['id'] == target['id'])['priority'] = 7
        drafts.save(self.model, expected_snapshot='snapshot', expected_digest=initial['baseDigest'],
                    expected_revision=0, table=table, reason='Reprioritize')
        result = drafts.diff(self.model, 1)
        self.assertEqual(result['baseApprovals']['ids'], [target['id']])
        self.assertEqual(result['approvalImpact']['changedRules'], [target['id']])
        self.assertFalse(result['approvalImpact']['domainOrOutputsChanged'])

    def test_revision_conflicts_and_source_preservation(self):
        original = self.file.read_bytes()
        initial = drafts.load(self.model)
        table = copy.deepcopy(initial['table'])
        table['title'] = 'FIFO draft'
        args = dict(expected_snapshot='snapshot', expected_digest=initial['baseDigest'],
                    expected_revision=0, table=table, reason='Review conditions')
        self.assertEqual(drafts.save(self.model, **args)['revision'], 1)
        self.assertEqual(drafts.load(self.model)['table']['title'], 'FIFO draft')
        self.assertEqual(self.file.read_bytes(), original)
        with self.assertRaises(drafts.DecisionDraftConflict):
            drafts.save(self.model, **args)
        self.file.write_bytes(original + b'\n')
        self.assertTrue(drafts.load(self.model)['stale'])
        with self.assertRaises(drafts.DecisionDraftConflict):
            drafts.save(self.model, **dict(args, expected_revision=1))
        current = drafts.load(self.model)
        rebased = dict(args, expected_revision=1, expected_digest=current['currentBaseDigest'])
        with self.assertRaises(drafts.DecisionDraftConflict):
            drafts.save(self.model, **rebased)
        self.assertEqual(drafts.save(self.model, **rebased, rebase=True)['revision'], 2)
        self.assertFalse(drafts.load(self.model)['stale'])

    def test_invalid_selector_and_unresolved_evidence(self):
        initial = drafts.load(self.model)
        table = copy.deepcopy(initial['table'])
        table['rules'][0]['selector']['missing'] = ['0']
        with self.assertRaises(ValueError):
            drafts.validate(self.model, table, initial['table'])
        table = copy.deepcopy(initial['table'])
        table['rules'][0]['sourceAnchorRefs'] = ['MISSING']
        with self.assertRaises(ValueError):
            drafts.validate(self.model, table, initial['table'])

    def test_saved_revision_can_be_paged_and_old_revision_is_rejected(self):
        initial = drafts.load(self.model)
        table = copy.deepcopy(initial['table'])
        table['title'] = 'Edited'
        args = dict(expected_snapshot='snapshot', expected_digest=initial['baseDigest'],
                    expected_revision=0, table=table, reason='Review')
        drafts.save(self.model, **args)
        self.model.anchor_spans = {a: {} for a in self.model.resolved}
        for record in self.model.records.values():
            record['artifact'] = 'ART-SPEC'
        with patch('combination_preview.related_links', return_value={}):
            page = decision_page(self.model, 0, 2, draft=1)
        self.assertEqual(page['title'], 'Edited')
        drafts.save(self.model, **dict(args, expected_revision=1))
        with self.assertRaises(drafts.DecisionDraftConflict):
            decision_page(self.model, 0, 2, draft=1)


if __name__ == '__main__':
    unittest.main()
