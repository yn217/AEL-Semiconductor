import tempfile
import unittest
import sqlite3
import json
from pathlib import Path
from unittest.mock import patch

import evidence_workbench as ew
from run_ledger import RunLedger


class EvidenceWorkbenchTest(unittest.TestCase):
    def test_projection_uses_committed_draft_and_original_offsets(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / '.sael' / 'coverage'
            folder.mkdir(parents=True)
            db = sqlite3.connect(folder / 'identity.sqlite3')
            db.execute('CREATE TABLE occurrences(occurrence_id TEXT,content_hash TEXT,text TEXT)')
            db.execute('INSERT INTO occurrences VALUES(?,?,?)', ('O', 'occ', 'Reset holds。Write waits。'))
            db.commit()
            db.close()
            ledger = RunLedger(folder / 'run.sqlite3')
            try:
                ledger.create_plan('P', 'dg', {'T': dict(scope_digest='s', obligations=['K'])})
                _, attempt, gen = ledger.lease('worker', 0, 10)
                ledger.start(attempt, gen)
                record = dict(outputRecord=dict(requirements=[dict(localDraftId='D', origin='EXPLICIT',
                    statement='Reset holds', evidence=[dict(occurrenceId='O', quote='Reset holds')])]))
                ledger.stage_result(attempt, {'K': json.dumps(record)})
                ledger.commit_result(attempt, gen)
                ledger.db.execute('INSERT INTO results VALUES(?,?,?,?,?)', ('OTHER', 'K', 'digest', 'attempt',
                    json.dumps(dict(outputRecord=dict(requirements=[dict(localDraftId='OTHER', origin='EXPLICIT',
                        statement='Other shard', evidence=[dict(occurrenceId='O', quote='Write waits')])])))))
                ledger.db.commit()
                shard = dict(plan=dict(scopeId='scope', tasks=[dict(taskId='T')]), occurrenceRefs={'O': dict(status='available',
                    version='R', documentId='S', digest='occ')})
                scope = dict(documents=[dict(revisionId='R', sourceId='S', sha256='doc')])
                with patch('origin_workbench.current_scope', return_value=([], scope)):
                    manifest, reqs, sections, links = ew.projection(tmp, 'snap', 'profile', shard, ledger)
                self.assertEqual(len(sections), 2)
                self.assertEqual(links[0]['locator']['start'], 0)
                self.assertEqual(links[0]['quote'], 'Reset holds')
                self.assertIn('/statement', next(iter(reqs.values()))['fields'])
                self.assertEqual(len(reqs), 1)
                self.assertEqual(len(links), 1)
                report = ew.evidence.build_ledger(links, manifest, reqs, sections, denominator_provisional=True)
                self.assertEqual(report['sections'][0]['status'], 'PARTIALLY_LINKED')
                self.assertEqual(report['sections'][1]['status'], 'UNMAPPED')
            finally:
                ledger.close()

    def test_preview_commit_and_review(self):
        manifest = dict(documents={'R': dict(sourceId='S', digest='doc', occurrences={'O': {}},
            occurrenceTexts={'O': 'Reset holds'}, occurrenceDigests={'O': 'occ'})})
        reqs = {'D': dict(revision=1, fields={'/statement': dict(origin='EXPLICIT')})}
        sections = [dict(sectionId='SEC', documentRevisionId='R', occurrenceId='O', start=0, end=11)]
        link = dict(linkId='L', requirementDraftId='D', requirementRevision=1, fieldPath='/statement',
            sourceId='S', documentRevisionId='R', sourceDigest='doc', occurrenceId='O', occurrenceDigest='occ',
            locator=dict(kind='TEXT_SPAN', textView='OCCURRENCE', offsetUnit='UNICODE_CODE_POINT', start=0, end=11),
            quote='Reset holds', role='PRIMARY', proposedBy='AI', semanticStatus='PENDING', reviewStatus='PENDING')
        with tempfile.TemporaryDirectory() as tmp, patch('evidence_workbench.projection',
                return_value=(manifest, reqs, sections, [link])):
            ledger = RunLedger(Path(tmp) / 'run.sqlite3')
            try:
                call = lambda op, payload=None: ew.action(tmp, 'snap', 'profile', {}, ledger, op, 'reviewer', 'check', payload)
                preview = call('evidence-preview')
                self.assertEqual(preview['linkResults']['L']['quoteStatus'], 'EXACT')
                call('evidence-refresh', dict(previewDigest=preview['previewDigest']))
                review = dict(linkId='L', semanticStatus='SUPPORTED')
                preview = call('evidence-review-preview', dict(review=review))
                call('evidence-review', dict(review=review, previewDigest=preview['previewDigest']))
                self.assertEqual(call('evidence-preview')['linkResults']['L']['semanticStatus'], 'SUPPORTED')
                with self.assertRaises(ValueError):
                    call('evidence-refresh', dict(previewDigest='stale'))
            finally:
                ledger.close()
