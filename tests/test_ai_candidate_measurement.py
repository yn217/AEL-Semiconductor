from pathlib import Path
import copy
import json
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))
import measure_ai_candidates as m

FIX = Path(__file__).parent / 'fixtures' / 'ai_candidate_quality'
TOOL = ROOT / 'tools' / 'measure_ai_candidates.py'


def load(name):
    return json.loads((FIX / name).read_text(encoding='utf-8'))


class MeasureCandidatesCliTest(unittest.TestCase):
    def run_cli(self, gold, cands):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        g, c, o = Path(tmp.name, 'gold.json'), Path(tmp.name, 'cands.json'), Path(tmp.name, 'out.json')
        g.write_text(json.dumps(gold), encoding='utf-8')
        c.write_text(json.dumps(cands), encoding='utf-8')
        proc = subprocess.run([sys.executable, str(TOOL), '--gold', str(g), '--candidates', str(c), '--out', str(o)],
                              capture_output=True, text=True, cwd=str(ROOT), encoding='utf-8')
        return proc, (json.loads(o.read_text(encoding='utf-8')) if o.exists() else None)

    def test_normal_control_gives_pass_with_full_precision_and_recall(self):
        proc, rep = self.run_cli(load('gold.json'), load('candidates_normal.json'))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('PASS', proc.stdout)
        s = rep['summary']
        self.assertEqual(rep['verdict'], 'PASS')
        self.assertEqual((s['total'], s['undetermined'], s['misses'], s['falsePositives']), (3, 0, 0, 0))
        self.assertEqual(s['precision'], 1.0)
        self.assertEqual(s['recall'], 1.0)
        self.assertEqual(s['controlFalseAlarmRate'], 0.0)
        self.assertEqual(rep['evidenceClass'], 'synthetic_fixture')
        self.assertEqual(len(rep['goldDigest']), 64)

    def test_fault_fixture_separates_miss_false_positive_forbidden_and_provenance(self):
        proc, rep = self.run_cli(load('gold.json'), load('candidates_fault.json'))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        s = rep['summary']
        self.assertEqual(s['misses'], 1)
        self.assertEqual(s['falsePositives'], 2)
        self.assertEqual(s['forbiddenHits'], 1)
        self.assertEqual(s['provenanceFailures'], 1)
        self.assertEqual(s['undetermined'], 1)
        self.assertEqual(s['controlFalseAlarmRate'], 1.0)
        self.assertEqual(rep['verdict'], 'NOT_RUN')

    def test_failure_without_undetermined_gives_fail_not_pass(self):
        cands = load('candidates_fault.json')
        cands['cases'][1]['status'] = 'ok'
        proc, rep = self.run_cli(load('gold.json'), cands)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(rep['summary']['undetermined'], 0)
        self.assertEqual(rep['verdict'], 'FAIL')

    def test_gold_case_without_candidate_result_is_undetermined_not_dropped(self):
        cands = load('candidates_normal.json')
        cands['cases'] = [c for c in cands['cases'] if c['id'] != 'G2']
        proc, rep = self.run_cli(load('gold.json'), cands)
        self.assertEqual(rep['summary']['total'], 3)
        self.assertEqual(rep['summary']['undetermined'], 1)
        self.assertEqual(rep['verdict'], 'NOT_RUN')

    def test_candidate_result_for_unknown_gold_case_is_rejected(self):
        cands = load('candidates_normal.json')
        cands['cases'].append({'id': 'NOPE', 'status': 'ok', 'candidates': []})
        with self.assertRaisesRegex(ValueError, 'unknown gold case'):
            m.merge(load('gold.json'), cands)

    def test_duplicate_gold_case_id_is_rejected(self):
        gold = load('gold.json')
        gold['cases'].append(copy.deepcopy(gold['cases'][0]))
        with self.assertRaisesRegex(ValueError, 'duplicate gold case id'):
            m.merge(gold, load('candidates_normal.json'))

    def test_missing_gold_file_exits_nonzero(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        proc = subprocess.run([sys.executable, str(TOOL), '--gold', str(Path(tmp.name, 'none.json')),
                               '--candidates', str(FIX / 'candidates_normal.json'),
                               '--out', str(Path(tmp.name, 'o.json'))],
                              capture_output=True, text=True, cwd=str(ROOT), encoding='utf-8')
        self.assertNotEqual(proc.returncode, 0)


if __name__ == '__main__':
    unittest.main()
