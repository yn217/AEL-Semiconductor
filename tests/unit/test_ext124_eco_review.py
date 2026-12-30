"""EXT-124 pinned synthetic before/after review. No ECO or run is applied."""
from copy import deepcopy
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest

from sael.analysis.eco_change_review import build_review


def snapshot(sid, records, hashes, runs=None):
    return SimpleNamespace(root='/fixture', profile='P', snapshot_id=sid,
        config={'projectId': 'fixture'}, records=records,
        record_digests={k: repr(v) for k, v in records.items()},
        sources={k: SimpleNamespace(hash=h) for k, h in hashes.items()},
        resolved={'A1', 'A2'}, runs=runs or {})


def fixture():
    records = {
        'ART1': dict(kind='Artifact'), 'ART2': dict(kind='Artifact'),
        'A1': dict(kind='Anchor', artifact='ART1'), 'A2': dict(kind='Anchor', artifact='ART2'),
        'R1': dict(kind='Requirement', sourceAnchors=['A1']),
        'R2': dict(kind='Requirement', sourceAnchors=['A2']),
        'O1': dict(kind='VerificationObligation', requirementId='R1'),
        'O2': dict(kind='VerificationObligation', requirementId='R2'),
        'P1': dict(kind='VerificationPattern', requirements=['R1'],
                   expected=[dict(id='C1', obligationRefs=['O1'])]),
        'P2': dict(kind='VerificationPattern', requirements=['R2'],
                   expected=[dict(id='C2', obligationRefs=['O2'])]),
        'EV1': dict(kind='EvidenceRun', results=[dict(patternId='P1', checkpointId='C1', status='pass')]),
        'EV2': dict(kind='EvidenceRun', results=[dict(patternId='P2', checkpointId='C2', status='pass')]),
    }
    return records


class EcoReviewTest(unittest.TestCase):
    def test_registered_fixture_source_change(self):
        from sael.source import model_loader
        root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as tmp:
            project = shutil.copytree(root / 'examples/sync_fifo', Path(tmp) / 'fifo',
                                      ignore=shutil.ignore_patterns('.sael-cache'))
            base = model_loader.load(project)
            with (project / 'rtl/sync_fifo.sv').open('a', encoding='utf8') as stream:
                stream.write('\n// synthetic ECO review\n')
            current = model_loader.load(project, full=True)
            review = build_review(base, current)
            self.assertIn('ART-RTL', review['changedIds'])
            self.assertTrue(review['revalidation'])
            self.assertEqual(review['verification'], 'not_established')

    def test_scoped_change_and_new_run_do_not_revalidate_unrelated_evidence(self):
        old = fixture()
        new = deepcopy(old)
        new['EV3'] = dict(kind='EvidenceRun', results=[dict(patternId='P1', checkpointId='C1', status='fail')])
        new['EV4'] = dict(kind='EvidenceRun', results=[dict(patternId='P2', checkpointId='C2', status='pass')])
        baseline = snapshot('S1', old, {'ART1': 'old', 'ART2': 'same'})
        current = snapshot('S2', new, {'ART1': 'new', 'ART2': 'same'}, {'EV3': 'current', 'EV4': 'current'})
        result = build_review(baseline, current)
        self.assertIn('ART1', result['changedIds'])
        self.assertEqual([o['obligationId'] for o in result['revalidation']], ['O1'])
        check = result['revalidation'][0]['checkpoints'][0]
        self.assertEqual(check['evidence'][0]['recordedStatus'], 'fail')
        self.assertEqual(check['state'], 'results_available')
        self.assertIn('EV2', result['unrelatedEvidenceIds'])
        self.assertIn('EV4', result['changedUnscopedEvidenceIds'])
        self.assertIn('EV1', result['historicalEvidenceIds'])
        self.assertEqual((result['approval'], result['verification']), ('not_applied', 'not_established'))

    def test_stale_or_unknown_runs_do_not_clear_pending(self):
        old = fixture()
        new = deepcopy(old)
        new['EV3'] = dict(kind='EvidenceRun', results=[dict(patternId='P1', checkpointId='C1', status='pass')])
        result = build_review(snapshot('S1', old, {'ART1': 'old', 'ART2': 'same'}),
                              snapshot('S2', new, {'ART1': 'new', 'ART2': 'same'}, {'EV3': 'stale'}))
        self.assertEqual(result['revalidation'][0]['state'], 'pending_revalidation')
        self.assertFalse(result['revalidation'][0]['checkpoints'][0]['evidence'][0]['eligibleForReview'])

    def test_no_change_and_invalid_scope(self):
        records = fixture()
        base = snapshot('S1', records, {'ART1': 'same', 'ART2': 'same'})
        current = snapshot('S2', deepcopy(records), {'ART1': 'same', 'ART2': 'same'})
        self.assertEqual(build_review(base, current)['revalidation'], [])
        current.config['projectId'] = 'other'
        with self.assertRaises(ValueError):
            build_review(base, current)
        with self.assertRaises(ValueError):
            build_review(base, base)

    def test_cached_rows_must_cover_the_selected_snapshot_pair(self):
        from sael.analysis.change_impact import compare
        base = snapshot('S1', fixture(), {'ART1': 'old', 'ART2': 'same'})
        current = snapshot('S2', fixture(), {'ART1': 'new', 'ART2': 'same'})
        rows = compare(base, current)
        self.assertEqual(build_review(base, current, rows)['changedIds'],
                         build_review(base, current)['changedIds'])
        with self.assertRaises(ValueError):
            build_review(base, current, list(rows)[:1])
        other = snapshot('S3', fixture(), {'ART1': 'old', 'ART2': 'same'})
        with self.assertRaises(ValueError):
            build_review(other, current, rows)
        base.config.clear()
        current.config.clear()
        with self.assertRaises(ValueError):
            build_review(base, current, rows)
