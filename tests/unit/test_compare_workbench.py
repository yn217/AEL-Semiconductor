import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import compare_workbench as cw
import pass_workbench
import run_workbench as rw
from run_ledger import RunLedger


class CompareWorkbenchTest(unittest.TestCase):
    def test_source_excerpt_and_windows_are_bound_to_original_revision(self):
        manifest = dict(documents={'V1': dict(sourceId='DOC', occurrences={'O': {'page': 2}},
            occurrenceDigests={'O': 'HASH'}, occurrenceTexts={'O': '原文😀abcdef'})})
        groups = [dict(obligation=json.dumps(['O', 'P', 1])), dict(obligation='invalid')]
        projected = cw.with_source_excerpts(groups, manifest, limit=3)
        source = projected[0]['sourceExcerpt']
        self.assertEqual((source['text'], source['nextOffset'], source['documentRevisionId']), ('原文😀', 3, 'V1'))
        self.assertIsNone(projected[1]['sourceExcerpt'])
        window = cw.source_window(manifest, 'O', 'HASH', 3, 3)
        self.assertEqual((window['text'], window['nextOffset']), ('abc', 6))
        with self.assertRaises(ValueError):
            cw.source_window(manifest, 'O', 'OLD', 0)
        with self.assertRaises(ValueError):
            cw.source_window(manifest, 'OTHER', 'HASH', 0)
        with self.assertRaises(ValueError):
            cw.source_window(manifest, 'O', 'HASH', 99)

    def test_partial_source_gap_is_visible_even_with_overlapping_evidence(self):
        sections = [dict(sectionId='S', occurrenceId='O', start=0, end=30)]
        links = [dict(requirementDraftId='A1', occurrenceId='O', locator=dict(start=0, end=10)),
                 dict(requirementDraftId='B1', occurrenceId='O', locator=dict(start=10, end=20))]
        gaps = cw.common_gap_candidates(sections, links, {'A1':'A','B1':'B'}, 'A', 'B', {'O'})
        self.assertEqual(gaps[0]['uncoveredRanges'], [[20,30]])
        self.assertEqual(gaps[0]['difference'], 'DIF-016')
        self.assertEqual(cw.common_gap_candidates(sections, links, {'A1':'A','B1':'B'}, 'A', 'B', set()), [])

    def test_bound_comparison_review_and_quarantine(self):
        entry = dict(occurrenceId='O', perspectiveId='P', perspectiveRevision=1)
        tasks = [dict(taskId=t, passId=p, status='PLANNED', primary=[entry]) for t, p in [('T1','A'), ('T2','B')]]
        shard = dict(plan=dict(planId='P', scopeDigest='S', snapshotId='V', profileId='F',
            tasks=tasks, passes=[dict(passId='A'), dict(passId='B')]))
        def draft(condition):
            return dict(localDraftId='D', origin='EXPLICIT', statement='accept rule', condition=condition,
                effect=dict(op='eq', args=[dict(op='symbol', name='accept'), dict(op='literal', value=1)]),
                evidence=[dict(locatorRef='L', quote='rule')])
        with tempfile.TemporaryDirectory() as tmp:
            ledger = RunLedger(Path(tmp) / 'run.sqlite3')
            try:
                key = rw.key(entry)
                ledger.create_plan('P', 'D', {t: dict(scope_digest='S', obligations=[key]) for t in ('T1','T2')})
                ledger.db.executescript(pass_workbench.SCHEMA)
                attempts = []
                for t, p, cond in [('T1','A',dict(op='symbol', name='reset')),
                                   ('T2','B',dict(op='not', args=[dict(op='symbol', name='reset')]))]:
                    _, att, gen = ledger.lease('w', 0, 100, task_id=t)
                    ledger.start(att, gen)
                    ledger.stage_result(att, {key: json.dumps(dict(outputRecord=dict(
                        occurrenceId='O', disposition='EXTRACTED', requirements=[draft(cond)])))})
                    ledger.commit_result(att, gen)
                    ledger.db.execute('INSERT INTO pass_attempts VALUES(?,?,?,?,?)',
                        (att, t, p, 'pkg', json.dumps(dict(isolation=dict(blindInput=True)))))
                    attempts.append(att)
                model = dict(kind='BOOLEAN_2STATE', signals=['reset','accept'], approvedBy='reviewer', assumptions=[])
                payload = dict(passA='A', passB='B', model=model)
                with patch('evidence_workbench.projection', return_value=({}, {}, [], [])):
                    call = lambda op, data: cw.action(tmp, 'V', 'F', shard, ledger, op, 'reviewer', 'check', data)
                    preview = call('compare-preview', payload)
                    self.assertEqual(preview['comparableCount'], 1)
                    self.assertIn('DIF-006', preview['groups'][0]['differences'])
                    call('compare-save', dict(payload, previewDigest=preview['previewDigest']))
                    review = dict(payload, groupId=preview['groups'][0]['id'], decision='NEEDS_CONTEXT')
                    rp = call('compare-review-preview', review)
                    call('compare-review', dict(review, previewDigest=rp['previewDigest']))
                    other = cw.action(tmp, 'V', 'F', shard, ledger, 'compare-review-preview', 'other',
                                      'independent review', review)
                    self.assertIn('previewDigest', other)
                    ledger.db.execute('UPDATE pass_attempts SET body=? WHERE attempt=?',
                        (json.dumps(dict(isolation=dict(blindInput=False))), attempts[0]))
                    page = call('compare-page', dict(comparisonId=preview['comparisonId']))
                    self.assertTrue(page['stale'])
            finally:
                ledger.close()
