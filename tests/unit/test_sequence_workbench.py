import sqlite3
import tempfile
import unittest
from pathlib import Path

import sequence_plan as plan
import sequence_workbench as workbench


class SequenceWorkbenchTest(unittest.TestCase):
    def test_inferred_rule_never_defines_expected_value(self):
        seq = dict(events=[dict(kind='req', cycle=0, clockDomain='clk')])
        spec = dict(observations={'o': dict(id='o', atKind='req', target='data', evidenceRefs=['e'])},
                    rules=[dict(id='r', observationId='o', origin='INFERRED', value=1, evidenceRefs=['e'])])
        result = workbench.evaluate(seq, spec)['observations'][0]
        self.assertEqual(result['definitionState'], 'UNKNOWN')
        self.assertIsNone(result['expectedValue'])

    def test_same_sample_and_offset_cannot_disagree(self):
        events = {'reset': {}}
        workbench.validate_time_condition(dict(kind='reset', offset=0, sameSample=True), events)
        for condition in (dict(kind='reset', offset=1, sameSample=True),
                          dict(kind='reset', offset=0, sameTransaction='yes')):
            with self.assertRaises(ValueError):
                workbench.validate_time_condition(condition, events)

    def test_state_paths_and_cross_domain_order_remain_unproven(self):
        events = {'a': dict(clockDomain='A'), 'b': dict(clockDomain='B')}
        path = plan.Plan(events, dict(mode='STATE_PATH', states=['idle', 'busy'], initialState='idle', length=2,
            transitions=[dict(id='start', **{'from': 'idle', 'to': 'busy', 'event': 'a'}),
                         dict(id='end', **{'from': 'busy', 'to': 'idle', 'event': 'b'})]))
        self.assertEqual(path.count, 1)
        self.assertEqual(path.at(0)['details']['states'], ['idle', 'busy', 'idle'])
        seq = dict(events=[plan.event('a', 0, events), plan.event('b', 1, events)], details={})
        result = workbench.evaluate(seq, dict(observations={}, rules=[], orderingConstraints=[dict(
            id='c', firstKind='a', secondKind='b', relation='BEFORE', role='STIMULUS', origin='EXPLICIT', evidenceRefs=['e'])]))
        self.assertEqual(result['orderingChecks'][0]['status'], 'UNKNOWN')

    def test_insertion_domain_and_interleaving(self):
        events = {k: dict(clockDomain='A') for k in ('req', 'aw', 'w', 'b', 'done', 'reset', 'abort')}
        events['abort']['clockDomain'] = 'B'
        p = plan.Plan(events, dict(mode='EVENT_INSERTION', events=['req', 'aw', 'w', 'b', 'done'],
                                   insertEvents=['reset', 'abort']))
        self.assertEqual(p.count, 30)
        self.assertEqual(p.at(0)['events'][0]['cycle'], -1)
        self.assertEqual(p.at(0)['events'][0]['kind'], 'reset')
        self.assertEqual(p.at(0)['events'][0]['relativeToEventId'], p.at(0)['events'][1]['eventId'])
        self.assertIsNone(p.at(3)['events'][-1]['cycle'])
        interleave = plan.Plan(events, dict(mode='INTERLEAVING', transactions=[
            dict(id='A', events=['req', 'done']), dict(id='B', events=['aw', 'b'])]))
        self.assertEqual(interleave.count, 6)
        for i in range(interleave.count):
            seq = interleave.at(i)['events']
            self.assertEqual([e['kind'] for e in seq if e['transactionId'] == 'A'], ['req', 'done'])

    def test_bound_sequence_approval_resume_and_observations(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root) / '.sael' / 'coverage'
            directory.mkdir(parents=True)
            db = sqlite3.connect(directory / 'identity.sqlite3')
            db.execute('CREATE TABLE occurrences(occurrence_id TEXT,content_hash TEXT,text TEXT,locator TEXT,'
                       'document_id TEXT,revision_id TEXT)')
            db.execute('INSERT INTO occurrences VALUES (?,?,?,?,?,?)', ('o', 'h', 'Reset inhibits write', '{}', 'd', 'v'))
            db.commit()
            db.close()
            scope = dict(coverageScopeId='s', snapshotId='snap', profileId='p', generation=1,
                documents=[dict(sourceId='d', revisionId='v', sha256='h')], entries=[dict(occurrenceId='o')])
            spec = dict(evidence=[dict(id='E', occurrenceId='o', start=0, quote='Reset inhibits write')],
                events=[dict(id=k, clockDomain='clk', evidenceRefs=['E']) for k in ('write', 'reset')],
                observations=[dict(id='accept', atKind='write', target='write_accept', evidenceRefs=['E'])],
                rules=[dict(id='R', observationId='accept', origin='EXPLICIT', value=0, evidenceRefs=['E'],
                            when=[dict(kind='reset', offset=0)])],
                policy=dict(mode='EVENT_INSERTION', events=['write'], insertEvents=['reset'], evidenceRefs=['E']))
            call = lambda op, actor, payload: workbench.action(root, scope, op, actor, 'checked', payload)
            token = call('sequence-preview', 'author', spec)['previewDigest']
            digest = call('sequence-save', 'author', dict(spec=spec, previewDigest=token))['specDigest']
            token = call('sequence-approve-preview', 'reviewer', dict(specDigest=digest))['previewDigest']
            call('sequence-approve', 'reviewer', dict(specDigest=digest, previewDigest=token))
            before = call('sequence-page', 'reviewer', dict(specDigest=digest, progressOnly=True))
            self.assertEqual(before['status'], 'NOT_STARTED')
            first = call('sequence-generate', 'reviewer', dict(specDigest=digest, size=1))
            restored = call('sequence-page', 'reviewer', dict(specDigest=digest, progressOnly=True))
            self.assertEqual(restored['cursor'], first['cursor'])
            self.assertEqual(first['cursor'], '1')
            final = call('sequence-generate', 'reviewer', dict(specDigest=digest, size=2))
            self.assertEqual(final['status'], 'COMPLETE_WITHIN_BOUND')
            detail = call('sequence-detail', 'reviewer', dict(specDigest=digest, index='1'))
            self.assertEqual(detail['sequence']['observations'][0]['expectedValue'], 0)
            detail = call('sequence-detail', 'reviewer', dict(specDigest=digest, index='0', eventIndex=1))
            self.assertEqual(detail['sequence']['observations'][0]['definitionState'], 'UNDEFINED_CANDIDATE')
