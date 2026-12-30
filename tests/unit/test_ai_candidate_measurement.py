from pathlib import Path
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))
import measure_ai_candidates as m

FIX = Path(__file__).resolve().parents[1] / 'fixtures' / 'ai_candidate_quality'
TOOL = ROOT / 'tools' / 'measure_ai_candidates.py'
FIXTURE_SOURCE = (FIX / 'source.txt').read_bytes()


def load(name):
    return json.loads((FIX / name).read_text(encoding='utf-8'))


def bind(cands, source_raw):
    digest = hashlib.sha256(source_raw).hexdigest()
    cands = copy.deepcopy(cands)
    for case in cands['cases']:
        for c in case.get('candidates', []):
            if c.get('sourceDigest') == '@SOURCE':
                c['sourceDigest'] = digest
    return cands


class MeasureCandidatesCliTest(unittest.TestCase):
    def test_structured_roles_and_independent_evidence_are_separate(self):
        gold = dict(kind='GoldSet', split='evaluation', reviewerRefs=['reviewer'], cases=[
            dict(id='C', authorRef='author', normalControl=False, label='defined', disagreements=[],
                 requiredAnchors=[dict(anchorRef='A', role='condition'), dict(anchorRef='A', role='expectation')])])
        candidates = dict(cases=[dict(id='C', status='ok', candidates=[
            dict(key='A', role='condition', anchor='source', sourceDigest='digest')])])
        metrics = m.role_measurement(gold, candidates, 'source text', 'digest')
        self.assertEqual(metrics['roleRecall']['value'], 0.5)
        self.assertEqual(m.acceptance_evidence(gold, 'not_checked', {})['status'], 'incomplete')
        self.assertEqual(m.role_measurement(gold, candidates, 'source text', 'wrong')['roleRecall']['value'], 0)

    def run_cli(self, gold, cands, source_raw=FIXTURE_SOURCE, manifest=False, input_pack=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        g, c, s = Path(tmp.name, 'gold.json'), Path(tmp.name, 'cands.json'), Path(tmp.name, 'source.txt')
        o, mf = Path(tmp.name, 'out.json'), Path(tmp.name, 'manifest.json')
        g.write_text(json.dumps(gold), encoding='utf-8')
        c.write_text(json.dumps(bind(cands, source_raw)), encoding='utf-8')
        s.write_bytes(source_raw)
        args = [sys.executable, str(TOOL), '--gold', str(g), '--candidates', str(c), '--source', str(s), '--out', str(o)]
        if manifest:
            args += ['--manifest', str(mf)]
        if input_pack is not None:
            p = Path(tmp.name, 'input.json')
            p.write_text(json.dumps(input_pack), encoding='utf-8')
            args += ['--input-pack', str(p)]
        proc = subprocess.run(args, capture_output=True, text=True, cwd=str(ROOT), encoding='utf-8')
        report = json.loads(o.read_text(encoding='utf-8')) if o.exists() else None
        saved = json.loads(mf.read_text(encoding='utf-8')) if mf.exists() else None
        return proc, report, saved

    def test_synthetic_fixture_measures_precision_recall_but_is_never_pass(self):
        proc, rep, _ = self.run_cli(load('gold.json'), load('candidates_normal.json'))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn('PASS', proc.stdout)
        s = rep['summary']
        self.assertEqual(rep['verdict'], 'NOT_RUN')
        self.assertEqual((s['total'], s['undetermined'], s['misses'], s['falsePositives']), (3, 0, 0, 0))
        self.assertEqual(s['precision'], 1.0)
        self.assertEqual(s['recall'], 1.0)
        self.assertEqual(s['controlFalseAlarmRate'], 0.0)
        self.assertEqual(rep['evidenceClass'], 'synthetic_fixture')
        self.assertEqual(len(rep['goldDigest']), 64)
        self.assertEqual(len(rep['sourceDigest']), 64)

    def test_measured_gold_with_normal_candidates_gives_pass(self):
        gold = load('gold.json')
        gold['evidenceClass'] = 'independent_gold'
        proc, rep, _ = self.run_cli(gold, load('candidates_normal.json'))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(rep['verdict'], 'PASS')

    def test_fault_fixture_separates_miss_false_positive_forbidden_and_provenance(self):
        proc, rep, _ = self.run_cli(load('gold.json'), load('candidates_fault.json'))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        s = rep['summary']
        self.assertEqual(s['misses'], 1)
        self.assertEqual(s['falsePositives'], 2)
        self.assertEqual(s['forbiddenHits'], 1)
        self.assertEqual(s['provenanceFailures'], 1)
        self.assertEqual(s['undetermined'], 1)
        self.assertEqual(s['controlFalseAlarmRate'], 1.0)
        self.assertEqual(rep['verdict'], 'NOT_RUN')

    def test_self_reported_provenance_cannot_rescue_a_missing_anchor(self):
        cands = load('candidates_normal.json')
        cands['cases'][0]['candidates'][1]['anchor'] = 'not-in-source'
        cands['cases'][0]['candidates'][1]['provenance'] = dict(anchorExists=True, digestMatch=True)
        _, rep, _ = self.run_cli(load('gold.json'), cands)
        self.assertEqual(rep['summary']['provenanceFailures'], 1)
        self.assertEqual(rep['summary']['misses'], 1)

    def test_wrong_source_digest_is_provenance_failure_not_hit(self):
        cands = load('candidates_normal.json')
        cands['cases'][1]['candidates'][0]['sourceDigest'] = 'deadbeef'
        _, rep, _ = self.run_cli(load('gold.json'), cands)
        self.assertEqual(rep['summary']['provenanceFailures'], 1)
        self.assertEqual(rep['summary']['misses'], 1)
        self.assertEqual(rep['summary']['falsePositives'], 0)

    def test_failure_without_undetermined_gives_fail_not_pass(self):
        cands = load('candidates_fault.json')
        cands['cases'][1]['status'] = 'ok'
        gold = load('gold.json')
        gold['evidenceClass'] = 'independent_gold'
        proc, rep, _ = self.run_cli(gold, cands)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(rep['summary']['undetermined'], 0)
        self.assertEqual(rep['verdict'], 'FAIL')

    def test_gold_case_without_candidate_result_is_undetermined_not_dropped(self):
        cands = load('candidates_normal.json')
        cands['cases'] = [c for c in cands['cases'] if c['id'] != 'G2']
        _, rep, _ = self.run_cli(load('gold.json'), cands)
        self.assertEqual(rep['summary']['total'], 3)
        self.assertEqual(rep['summary']['undetermined'], 1)
        self.assertEqual(rep['verdict'], 'NOT_RUN')

    def test_stopped_at_fifty_keeps_unprocessed_obligations_apart_from_misses(self):
        keys = [f'K{i:02d}' for i in range(50)]
        source = ' '.join(f'anchor-{k}' for k in keys).encode('utf-8')
        gold = dict(goldVersion='stop-50', evidenceClass='independent_gold',
                    cases=[dict(id='S1', required=keys)])
        cands = dict(run=load('candidates_normal.json')['run'],
                     cases=[dict(id='S1', status='ok', unprocessed=keys[30:],
                                 candidates=[dict(key=k, anchor=f'anchor-{k}', sourceDigest='@SOURCE')
                                             for k in keys[:30]])])
        proc, rep, _ = self.run_cli(gold, cands, source_raw=source)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        s = rep['summary']
        self.assertEqual((s['misses'], s['unprocessedObligations'], s['falsePositives']), (0, 20, 0))
        self.assertEqual(s['recall'], 0.6)
        self.assertEqual(rep['verdict'], 'NOT_RUN')

    def test_candidate_result_for_unknown_gold_case_is_rejected(self):
        cands = load('candidates_normal.json')
        cands['cases'].append({'id': 'NOPE', 'status': 'ok', 'candidates': []})
        with self.assertRaisesRegex(ValueError, 'unknown gold case'):
            m.merge(load('gold.json'), cands, '', '')

    def test_duplicate_gold_case_id_is_rejected(self):
        gold = load('gold.json')
        gold['cases'].append(copy.deepcopy(gold['cases'][0]))
        with self.assertRaisesRegex(ValueError, 'duplicate gold case id'):
            m.merge(gold, load('candidates_normal.json'), '', '')

    def test_manifest_is_written_for_measured_gold(self):
        gold = load('gold.json')
        gold['evidenceClass'] = 'independent_gold'
        cands = load('candidates_normal.json')
        proc, _, saved = self.run_cli(gold, cands, manifest=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(len(saved['runs']), 1)
        run = saved['runs'][0]
        self.assertEqual((run['modelVersion'], run['promptVersion']), ('fixture-model', 'fixture-prompt'))
        self.assertEqual(len(run['inputDigest']), 64)
        self.assertEqual(run['metrics']['verdict'], 'PASS')

    def test_manifest_refuses_synthetic_gold(self):
        proc, _, saved = self.run_cli(load('gold.json'), load('candidates_normal.json'), manifest=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn('manifest not written', proc.stderr)
        self.assertIsNone(saved)

    def test_input_pack_without_gold_is_checked_and_not_leaked(self):
        pack = {'units': [{'unitId': 'U1', 'text': 'spec text without answers'}]}
        proc, rep, _ = self.run_cli(load('gold.json'), load('candidates_normal.json'), input_pack=pack)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse(rep['inputLeak']['leaked'])
        self.assertEqual(rep['verdict'], 'NOT_RUN')

    def test_gold_key_in_model_input_is_leak_and_fails_without_manifest(self):
        gold = load('gold.json')
        gold['evidenceClass'] = 'independent_gold'
        pack = {'units': [{'unitId': 'U1', 'text': 'contains R2 directly'}]}
        proc, rep, saved = self.run_cli(gold, load('candidates_normal.json'), manifest=True, input_pack=pack)
        self.assertEqual(proc.returncode, 3)
        self.assertTrue(rep['inputLeak']['leaked'])
        self.assertEqual(rep['inputLeak']['hits'], [{'unitId': 'U1', 'needle': 'R2'}])
        self.assertEqual(rep['verdict'], 'FAIL')
        self.assertIsNone(saved)

    def test_gold_digest_in_model_input_is_leak(self):
        gold = load('gold.json')
        gold['evidenceClass'] = 'independent_gold'
        digest = m._digest(gold)
        pack = {'units': [{'unitId': 'U9', 'text': f'copied {digest}'}]}
        proc, rep, _ = self.run_cli(gold, load('candidates_normal.json'), input_pack=pack)
        self.assertEqual(proc.returncode, 3)
        self.assertTrue(rep['inputLeak']['leaked'])

    def test_no_input_pack_records_not_checked_instead_of_pass(self):
        gold = load('gold.json')
        gold['evidenceClass'] = 'independent_gold'
        proc, rep, _ = self.run_cli(gold, load('candidates_normal.json'))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(rep['inputLeak'], 'not_checked')
        self.assertEqual(rep['verdict'], 'PASS')

    def test_missing_gold_file_exits_nonzero(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        proc = subprocess.run([sys.executable, str(TOOL), '--gold', str(Path(tmp.name, 'none.json')),
                               '--candidates', str(FIX / 'candidates_normal.json'),
                               '--source', str(FIX / 'source.txt'),
                               '--out', str(Path(tmp.name, 'o.json'))],
                              capture_output=True, text=True, cwd=str(ROOT), encoding='utf-8')
        self.assertNotEqual(proc.returncode, 0)

    def test_goldset_form_is_scored_and_disagreements_are_recorded(self):
        flat = load('gold.json')
        first = flat['cases'][0]['id']
        goldset = dict(kind='GoldSet', id='GS1', version='v1', snapshotId='s', profileId='p',
                       reviewerRefs=['rev-a', 'rev-b'], digest='sha256:' + '0' * 64, split='evaluation',
                       cases=[dict(id=c['id'], targetKey='t-' + c['id'], authorRef='author', sourceRefs=['src'],
                                   label='defined', normalControl=bool(c.get('control')),
                                   requiredAnchors=[dict(anchorRef=k, role='r', expectation='e')
                                                    for k in c.get('required', [])],
                                   alternatives=[], forbiddenCandidates=c.get('forbidden', []),
                                   faultInjection=None,
                                   disagreements=[dict(reviewerRef='rev-b', note='n')] if c['id'] == first else [])
                              for c in flat['cases']])
        proc, rep, _ = self.run_cli(goldset, load('candidates_normal.json'))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(rep['evidenceClass'], 'goldset:evaluation')
        self.assertEqual(rep['summary']['misses'], 0)
        self.assertEqual(rep['disagreements'], dict(total=1, byCase={c['id']: int(c['id'] == first) for c in flat['cases']},
                                                    casesWithDisagreement=[first], reviewers=['rev-b']))
        self.assertEqual(len(rep['goldDigest']), 64)

    def test_goldset_alternatives_are_rejected_not_silently_scored(self):
        flat = load('gold.json')
        goldset = dict(kind='GoldSet', version='v1', split='evaluation',
                       cases=[dict(id=flat['cases'][0]['id'], alternatives=[['A', 'B']], requiredAnchors=[],
                                   forbiddenCandidates=[], normalControl=False, disagreements=[])])
        with self.assertRaisesRegex(ValueError, 'alternatives are not supported'):
            m.load_gold(goldset)

    def test_legacy_gold_reports_disagreements_as_not_recorded(self):
        proc, rep, _ = self.run_cli(load('gold.json'), load('candidates_normal.json'))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(rep['disagreements'], 'not_recorded')

    def test_report_records_run_provenance_from_candidates(self):
        proc, rep, _ = self.run_cli(load('gold.json'), load('candidates_normal.json'))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(rep['run']['modelVersion'], 'fixture-model')
        self.assertEqual(rep['run']['promptVersion'], 'fixture-prompt')

    def test_repro_command_names_input_pack_and_manifest_actually_used(self):
        gold = load('gold.json')
        gold['evidenceClass'] = 'independent_gold'
        pack = {'units': [{'unitId': 'U1', 'text': 'spec text'}]}
        _, rep, _ = self.run_cli(gold, load('candidates_normal.json'), manifest=True, input_pack=pack)
        self.assertIn('--input-pack', rep['reproCommand'])
        self.assertIn('--manifest', rep['reproCommand'])
        self.assertEqual(len(rep['inputPackDigest']), 64)

    def test_unrecorded_model_version_is_not_pass_and_not_manifested(self):
        gold = load('gold.json')
        gold['evidenceClass'] = 'independent_gold'
        cands = load('candidates_normal.json')
        del cands['run']['modelVersion']
        proc, rep, saved = self.run_cli(gold, cands, manifest=True)
        self.assertEqual(rep['run']['modelVersion'], 'not_recorded')
        self.assertEqual(rep['verdict'], 'NOT_RUN')
        self.assertEqual(proc.returncode, 2)
        self.assertIsNone(saved)

    def test_goldset_violating_contract_is_rejected(self):
        flat = load('gold.json')
        goldset = dict(kind='GoldSet', version='v1', split='evaluation', reviewerRefs=['author'],
                       cases=[dict(id=flat['cases'][0]['id'], alternatives=[], requiredAnchors=[],
                                   forbiddenCandidates=[], normalControl=False, disagreements=[],
                                   authorRef='author')])
        with self.assertRaises(ValueError):
            m.load_gold(goldset)

    def test_report_marks_missing_run_provenance_as_not_recorded(self):
        cands = load('candidates_normal.json')
        del cands['run']
        proc, rep, _ = self.run_cli(load('gold.json'), cands)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(rep['run']['targetVersion'], 'not_recorded')
        self.assertEqual(rep['verdict'], 'NOT_RUN')


if __name__ == '__main__':
    unittest.main()
