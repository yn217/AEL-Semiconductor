import unittest
from types import SimpleNamespace

from checkpoint_evidence import CheckpointEvidence
from pattern_catalog_evidence import summarize


class PatternCatalogEvidenceTest(unittest.TestCase):
    def test_states_keep_demo_stale_and_missing_separate(self):
        model = SimpleNamespace(profile='p', runs={'R1': 'demo', 'R2': 'stale', 'R3': 'current'},
            by_kind={'EvidenceRun': [
                dict(id='R1', runId='1', profileId='p', provenance='synthetic',
                     results=[dict(patternId='VP', checkpointId='A', status='pass', reason='demo')]),
                dict(id='R2', runId='2', profileId='p', provenance='tool',
                     results=[dict(patternId='VP', checkpointId='B', status='pass', reason='old')]),
                dict(id='R3', runId='3', profileId='p', provenance='tool',
                     results=[dict(patternId='VP', checkpointId='C', status='fail', reason='failure')])
            ]})
        index = SimpleNamespace(patterns={'VP': {'profiles': ['p'], 'expected': [{'id': x} for x in 'ABCD']}},
            non_implementation_links={'VP': [
                dict(id='T1', relation='realized_by', reviewState='approved', scope=['p']),
                dict(id='T2', relation='realized_by', reviewState='proposed', scope=['p']),
                dict(id='T3', relation='realized_by', reviewState='approved', scope=['other']),
                dict(id='T4', relation='realized_by', reviewState='approved', scope=['p'])]})
        result = summarize(index, CheckpointEvidence(model), 'VP', 'p', {'T1', 'T2', 'T3'})
        self.assertEqual(result['checkpointStates'], dict(demo=1, stale=1, fail=1, not_run=1))
        self.assertEqual(result['approvedImplementationLinks'], 1)
        self.assertEqual(result['verdict'], 'fail')
        self.assertTrue(result['profileApplicable'])
        other = summarize(index, CheckpointEvidence(model), 'VP', 'other', {'T3'})
        self.assertFalse(other['profileApplicable'])
        self.assertEqual(other['checkpointStates'], {})
        self.assertEqual(other['verdict'], 'unknown')

    def test_links_and_run_completion_do_not_supply_missing_checkpoint_verdicts(self):
        model = SimpleNamespace(profile='p', runs={'R': 'current'}, by_kind={'EvidenceRun': [
            dict(id='R', runId='R', profileId='p', provenance='tool',
                 results=[dict(patternId='VP', checkpointId='A', status='pass', reason='observed')])]})
        index = SimpleNamespace(patterns={'VP': {'profiles': ['p'], 'expected': [{'id': 'A'}, {'id': 'B'}]}},
            non_implementation_links={'VP': [dict(id='T', relation='realized_by', reviewState='approved', scope=['p'])]})
        summary = summarize(index, CheckpointEvidence(model), 'VP', 'p', {'T'})
        self.assertEqual((summary['verdict'], summary['approvedImplementationLinks']), ('incomplete', 1))
        model.by_kind['EvidenceRun'][0]['results'].append(
            dict(patternId='VP', checkpointId='B', status='pass', reason='observed'))
        summary = summarize(index, CheckpointEvidence(model), 'VP', 'p', set())
        self.assertEqual(summary['recordedVerdict'], 'pass')
        self.assertEqual(summary['verdict'], 'incomplete')
