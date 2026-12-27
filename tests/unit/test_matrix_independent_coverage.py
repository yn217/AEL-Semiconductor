"""Current measured coverage stays separate from links and run outcomes."""
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from integration import test_matrix_mixed_states_http as mixed


def build_coverage_mixed(directory):
    project = mixed.build(directory)
    sidecar = project / '.sael'
    data = b'coverage fixture 3/4\n'
    (project / 'verif/coverage.txt').write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    artifact = dict(schemaVersion=1, kind='Artifact', id='ART-COV-MIX', title='Coverage', revision=1,
        lifecycle='draft', owner='fixture', artifactKind='coverage', path='verif/coverage.txt',
        contentHash=digest, profiles=['default'])
    (sidecar / 'artifacts/ART-COV-MIX.json').write_text(json.dumps(artifact), encoding='utf8')
    for name, run_id, covered in (('EV-MIX', 'run-mixed', 3), ('EV-OLD', 'run-old', 4),
                                  ('EV-DEMO', 'run-demo', 1)):
        path = sidecar / 'evidence' / (hashlib.sha256(run_id.encode()).hexdigest() + '.json')
        run = json.loads(path.read_text(encoding='utf8'))
        run['artifacts'].append('ART-COV-MIX')
        run['coverageMeasurements'] = [dict(id='COV-' + name + '-' + suffix, requirementId='REQ-FIFO-003-' + suffix,
            artifactId='ART-COV-MIX', contentHash=digest, metric='bins', covered=covered, total=4)
            for suffix in ('A', 'B', 'C')]
        path.write_text(json.dumps(run), encoding='utf8')
    return project


class IndependentCoverageTest(unittest.TestCase):
    def test_mixed_runs_and_candidate_sva_do_not_change_measurement_or_approval(self):
        with TemporaryDirectory() as directory:
            project = build_coverage_mixed(directory)
            model = mixed.model_loader.load(project)
            self.assertEqual([model.runs[k] for k in ('EV-MIX', 'EV-OLD', 'EV-DEMO')],
                             ['current', 'stale', 'demo'])
            with mixed.matrix_server(model) as get:
                page = get('matrix', size=100)
                rows = {r['ob']['id']: r for r in page['items'] if r['ob']}
                for key in (mixed.PASS_OB, mixed.FAIL_OB, mixed.NOTRUN_OB):
                    row = rows[key]
                    self.assertEqual(row['measuredCoverage']['count'], 1)
                    self.assertEqual(row['measuredCoverage']['items'][0]['covered'], 3)
                    self.assertEqual(row['measuredCoverage']['items'][0]['runId'], 'run-mixed')
                    self.assertNotIn('coverage', row['counts'])  # measurement is not an approved link
                self.assertIn('観測未リンク', rows[mixed.FAIL_OB]['flags'])  # candidate SVA is not approval
                self.assertIn('current FAIL', rows[mixed.FAIL_OB]['observations'])
                self.assertIn('stale PASS', rows[mixed.NOTRUN_OB]['observations'])
                self.assertIn('DEMO PASS', rows[mixed.NOTRUN_OB]['observations'])
                self.assertEqual(rows[mixed.APPROVED_OB]['measuredCoverage']['count'], 0)
                self.assertEqual(get('matrix-coverage')['summary']['functionalCoverage']['measurements'], 3)


if __name__ == '__main__':
    unittest.main()
