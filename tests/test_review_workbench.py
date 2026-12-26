import sqlite3
import unittest

import review_workbench as rw


class ReviewWorkbenchTest(unittest.TestCase):
    def test_blind_review_and_conflicting_replay(self):
        db = sqlite3.connect(':memory:', isolation_level=None)
        db.execute('CREATE TABLE results(task_id TEXT,key TEXT,digest TEXT)')
        shard = {'plan': {'scopeDigest': 'scope', 'snapshotId': 'snapshot', 'profileId': 'profile',
                 'expected': [{'occurrenceId': 'O', 'perspectiveId': 'P', 'revision': 1}]}}
        plan = rw.create_plan(db, shard, {'policyVersion': '1', 'modes': ['BLIND_REVIEW'],
                                        'perspectives': ['REV-004']}, 'author')
        ob = plan['obligations'][0]
        pkg = rw.prepare_input(db, plan['id'], ob['reviewObligationId'],
                               {'occurrenceId': 'O', 'digest': 'hash', 'text': 'reset rule'},
                               requirements=['private finding'])
        self.assertNotIn('requirements', pkg)
        result = {'reviewObligationId': ob['reviewObligationId'], 'mode': ob['mode'],
                  'occurrenceId': 'O', 'reviewPerspectiveId': 'REV-004', 'inputDigest': pkg['inputDigest'],
                  'result': 'FINDING', 'findings': [{'localFindingId': 'F', 'kind': 'MISSING_EXCEPTION',
                                                    'evidenceRefs': ['E']}]}
        self.assertEqual(rw.record_result(db, ob, pkg, result, {'E'}), 'SAVED')
        self.assertEqual(rw.record_result(db, ob, pkg, result, {'E'}), 'UNCHANGED')
        with self.assertRaises(ValueError):
            rw.record_result(db, ob, pkg, dict(result, result='UNCERTAIN', findings=[], reason='unknown'), {'E'})
        fid = db.execute('SELECT id FROM gap_review_findings').fetchone()[0]
        rw.transition(db, fid, 'TRIAGED', 'reviewer', 'review')
        self.assertEqual(db.execute('SELECT count(*) FROM gap_review_history').fetchone()[0], 1)
