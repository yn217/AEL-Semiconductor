import copy
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import decision_drafts as drafts
from combination_preview import decision_page


class DecisionDraftTests(unittest.TestCase):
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
        self.model.anchor_spans = {a: {} for a in self.model.resolved}
        self.model.records = {a: {'kind': 'Anchor', 'artifact': 'A'} for a in self.model.resolved}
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
