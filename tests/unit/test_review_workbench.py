import sqlite3
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

import review_workbench as rw


class ReviewWorkbenchTest(unittest.TestCase):
    def test_fresh_recheck_after_blind_finding(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / '.sael' / 'coverage'
            folder.mkdir(parents=True)
            identity = sqlite3.connect(folder / 'identity.sqlite3')
            identity.execute('CREATE TABLE occurrences(occurrence_id TEXT,content_hash TEXT,text TEXT)')
            identity.execute('INSERT INTO occurrences VALUES (?,?,?)', ('O', 'hash', 'Reset prevents writes'))
            identity.commit()
            identity.close()
            db = sqlite3.connect(':memory:', isolation_level=None)
            db.execute('CREATE TABLE results(task_id TEXT,key TEXT,digest TEXT,payload TEXT)')
            shard = {'plan': {'scopeDigest': 's', 'snapshotId': 'v', 'profileId': 'p',
                'expected': [{'occurrenceId': 'O', 'perspectiveId': 'P', 'revision': 1}]},
                'occurrenceRefs': {'O': {'digest': 'hash', 'status': 'available'}}}
            def act(op, actor='reviewer', **payload):
                return rw.action(tmp, shard, db, op, actor, 'test', payload)
            plan = act('gap-create', policy={'policyVersion': '1', 'modes': ['BLIND_REVIEW'],
                                             'perspectives': ['REV-013']})['id']
            ob = act('gap-page', planId=plan)['obligations'][0]
            pkg = act('gap-input', planId=plan, obligationId=ob['reviewObligationId'])
            result = dict(reviewObligationId=ob['reviewObligationId'], mode=ob['mode'], occurrenceId='O',
                          reviewPerspectiveId='REV-013', inputDigest=pkg['inputDigest'], result='FINDING',
                          findings=[dict(localFindingId='F', kind='MISSING_EXCEPTION',
                                         evidenceRefs=[pkg['source']['locatorRef']])])
            act('gap-submit', planId=plan, obligationId=ob['reviewObligationId'], result=result)
            fid = act('gap-page', planId=plan)['findings'][0]['id']
            for state in ('TRIAGED', 'FIX_PROPOSED', 'RECHECK_PENDING'):
                act('gap-transition', actor='fixer', planId=plan, findingId=fid, state=state,
                    fixCandidate={'statement': 'Reset prevents writes'})
            with self.assertRaises(ValueError):
                act('gap-recheck', actor='fixer', planId=plan, findingId=fid)
            rid = act('gap-recheck', planId=plan, findingId=fid)['obligationId']
            self.assertNotEqual(rid, ob['reviewObligationId'])
            recheck = act('gap-input', planId=plan, obligationId=rid)
            self.assertEqual(recheck['fixReview']['findingId'], fid)
            checked = dict(reviewObligationId=rid, mode='REVERSE_REVIEW', occurrenceId='O',
                reviewPerspectiveId='REV-013', inputDigest=recheck['inputDigest'], result='NO_FINDING',
                findings=[], checkedTargets=['reset'], method='manual', limitations='local',
                evidenceRefs=[recheck['source']['locatorRef']])
            act('gap-submit', planId=plan, obligationId=rid, result=checked)
            resolved = act('gap-transition', planId=plan, findingId=fid, state='RESOLVED',
                           recheckObligationId=rid)
            self.assertEqual(resolved['state'], 'RESOLVED')
            db.close()

    def test_real_source_is_bound_to_review_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / '.sael' / 'coverage'
            folder.mkdir(parents=True)
            identity = sqlite3.connect(folder / 'identity.sqlite3')
            identity.execute('CREATE TABLE occurrences(occurrence_id TEXT,content_hash TEXT,text TEXT)')
            identity.execute('INSERT INTO occurrences VALUES (?,?,?)', ('O', 'hash', 'reset rule'))
            identity.commit()
            identity.close()
            db = sqlite3.connect(':memory:', isolation_level=None)
            db.execute('CREATE TABLE results(task_id TEXT,key TEXT,digest TEXT,payload TEXT)')
            shard = {'plan': {'scopeDigest': 's', 'snapshotId': 'v', 'profileId': 'p',
                'expected': [{'occurrenceId': 'O', 'perspectiveId': 'P', 'revision': 1}]},
                'occurrenceRefs': {'O': {'digest': 'hash', 'status': 'available'}}}
            plan = rw.action(tmp, shard, db, 'gap-create', 'author', 'test', {'policy': {
                'policyVersion': '1', 'modes': ['BLIND_REVIEW'], 'perspectives': ['REV-004']}})
            page = rw.action(tmp, shard, db, 'gap-page', 'author', 'test', {'planId': plan['id']})
            ob = page['obligations'][0]
            args = {'planId': plan['id'], 'obligationId': ob['reviewObligationId']}
            pkg = rw.action(tmp, shard, db, 'gap-input', 'author', 'test', args)
            self.assertEqual(pkg['source']['text'], 'reset rule')
            result = {'reviewObligationId': ob['reviewObligationId'], 'mode': ob['mode'],
                'occurrenceId': 'O', 'reviewPerspectiveId': 'REV-004', 'inputDigest': pkg['inputDigest'],
                'result': 'NO_FINDING', 'findings': [], 'checkedTargets': ['reset'], 'method': 'manual',
                'evidenceRefs': [pkg['source']['locatorRef']], 'limitations': 'local'}
            self.assertEqual(rw.action(tmp, shard, db, 'gap-submit', 'reviewer', 'test',
                                       dict(args, result=result))['status'], 'SAVED')
            negative = rw.action(tmp, shard, db, 'gap-create', 'author', 'test', {'policy': {
                'policyVersion': '2', 'modes': ['NEGATIVE_REVIEW'], 'perspectives': ['REV-004']}})['id']
            neg = rw.action(tmp, shard, db, 'gap-page', 'author', 'test', {'planId': negative})['obligations'][0]
            negargs = dict(planId=negative, obligationId=neg['reviewObligationId'])
            with self.assertRaises(ValueError):
                rw.action(tmp, shard, db, 'gap-negative-compare', 'reviewer', 'test', negargs)
            blind = rw.action(tmp, shard, db, 'gap-input', 'reviewer', 'test', negargs)
            self.assertNotIn('requirements', blind)
            blind_result = dict(result, reviewObligationId=neg['reviewObligationId'], mode='NEGATIVE_REVIEW',
                                inputDigest=blind['inputDigest'])
            rw.action(tmp, shard, db, 'gap-submit', 'reviewer', 'test', dict(negargs, result=blind_result))
            cid = rw.action(tmp, shard, db, 'gap-negative-compare', 'reviewer', 'test', negargs)['obligationId']
            compare = rw.action(tmp, shard, db, 'gap-input', 'reviewer', 'test', dict(negargs, obligationId=cid))
            self.assertEqual(compare['stage'], 'COMPARE')
            self.assertEqual(compare['priorFindings'][0]['blindResult'], blind_result)
            self.assertNotEqual(compare['inputDigest'], blind['inputDigest'])

    @patch('review_workbench.time.time', return_value=1234.0)
    def test_blind_review_and_conflicting_replay(self, _clock):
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
        rw.transition(db, fid, 'FIX_PROPOSED', 'fixer', 'proposed fix',
                      fix_candidate={'statement': 'Reset prevents acceptance'})
        rw.transition(db, fid, 'RECHECK_PENDING', 'fixer', 'await review')
        with self.assertRaises(ValueError):
            rw.transition(db, fid, 'RESOLVED', 'reviewer', 'done')
        recheck = dict(ob, reviewObligationId='other', mode='REVERSE_REVIEW')
        check_package = {'inputDigest': 'new'}
        check_result = {'reviewObligationId': 'other', 'mode': 'REVERSE_REVIEW', 'occurrenceId': 'O',
                        'reviewPerspectiveId': ob['reviewPerspectiveId'], 'inputDigest': 'new',
                        'result': 'NO_FINDING', 'findings': [], 'checkedTargets': ['reset'], 'method': 'review',
                        'evidenceRefs': ['E'], 'limitations': 'local'}
        fix = __import__('json').loads(db.execute('SELECT body FROM gap_review_findings WHERE id=?', (fid,)).fetchone()[0])
        db.execute('INSERT INTO gap_review_inputs VALUES (?,?,?)', ('other', plan['id'],
            __import__('json').dumps({'fixReview': {'findingId': fid, 'proposedAt': fix['fixProposedAt'],
                                                   'candidateDigest': fix['fixCandidateDigest']}})))
        rw.record_result(db, recheck, check_package, check_result, {'E'}, actor='reviewer')
        seq = db.execute("SELECT seq FROM gap_review_order WHERE kind='RESULT_RECORDED' AND ref='other'").fetchone()[0]
        db.execute('UPDATE gap_review_order SET seq=-1 WHERE seq=?', (seq,))
        with self.assertRaisesRegex(ValueError, 'after the proposed fix'):
            rw.transition(db, fid, 'RESOLVED', 'reviewer', 'too early', recheck_id='other',
                          plan={'obligations': [ob, recheck]})
        db.execute('UPDATE gap_review_order SET seq=? WHERE seq=-1', (seq,))
        state = rw.transition(db, fid, 'RESOLVED', 'reviewer', 'verified', recheck_id='other',
                              plan={'obligations': [ob, recheck]})
        self.assertEqual(state['recheckObligationId'], 'other')
