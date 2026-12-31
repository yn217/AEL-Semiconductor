from pathlib import Path
from tempfile import TemporaryDirectory
import json
import shutil
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from evidence_adapters import register_reports, normalize_coverage

BINS = [dict(id='b1', kind='normal', atLeast=1), dict(id='b2', kind='normal', atLeast=1)]


def cov(tool='cov-a', profile='default', measurements=None, **extra):
    ms = [dict(definitionDigest='D', instanceRef='I', binRef='b1', status='measured', hitCount=3)] if measurements is None else measurements
    return dict(kind='coverage', snapshotId='S', profileId=profile, tool=tool, definitionDigest='D', instanceRef='I',
                bins=BINS, measurements=ms, provenance='tool', **extra)


FORMAL = dict(kind='formal', snapshotId='S', profileId='default', tool='fv', provenance='tool', results=[
    dict(taskRef='T', propertyRef='P', toolStatus='proven', provenance='tool', vacuous=False, coverReached=True,
         assumptions=[dict(id='A', satisfiable=True)])])


class AdapterTests(unittest.TestCase):
    def test_fixed_reports_through_cli_do_not_modify_project(self):
        import sael
        import model_loader
        root = Path(__file__).resolve().parents[2]
        with TemporaryDirectory() as tmp:
            project = Path(tmp) / 'fifo'
            shutil.copytree(root / 'examples/sync_fifo', project)
            model = model_loader.load(project)
            reports = [dict(cov(), snapshotId=model.snapshot_id, profileId=model.profile),
                       dict(FORMAL, snapshotId=model.snapshot_id, profileId=model.profile)]
            path = project / 'reports.json'
            path.write_text(json.dumps(reports), encoding='utf8')
            original = path.read_bytes()
            result, code = sael.execute(sael.parse(['--project', str(project), 'evidence', 'normalize', 'reports.json']))
            self.assertEqual(code, 0)
            self.assertEqual(len(result['registered']['coverage']), 1)
            self.assertEqual(len(result['registered']['formal']), 1)
            self.assertFalse(result['merged'])
            self.assertIn('evidence normalize reports.json', result['reproduceCommand'])
            self.assertEqual(path.read_bytes(), original)
            self.assertFalse((project / '.sael-workbench').exists())

    def test_embedded_tool_and_profile_mismatches_do_not_contribute(self):
        measurement = dict(definitionDigest='D', instanceRef='I', binRef='b1', status='measured', hitCount=3,
                           tool='other', profileId='default')
        coverage = cov(measurements=[measurement, dict(measurement, tool='cov-a', profileId='other')])
        formal = dict(FORMAL, results=[FORMAL['results'][0], dict(FORMAL['results'][0], tool='other')])
        result = register_reports([coverage, formal], 'S', 'default')['registered']
        c, f = result['coverage'][0], result['formal'][0]
        self.assertEqual(c['result']['normal']['knownCovered'], 0)
        self.assertEqual(len(c['result']['rejectedMeasurements']), 2)
        self.assertEqual(len(f['results']), 1)
        self.assertEqual(f['results'][0]['tool'], 'fv')
        self.assertEqual(f['rejected'][0]['reason'], 'tool_mismatch')

    def test_coverage_and_formal_register_separately_with_own_provenance(self):
        out = register_reports([cov(), FORMAL], 'S', 'default')
        c, f = out['registered']['coverage'][0], out['registered']['formal'][0]
        self.assertEqual((c['provenance'], f['kind'], f['results'][0]['provenance']), ('coverage', 'formal', 'formal'))
        self.assertFalse(out['merged'])
        self.assertFalse(c['provesProperty'])
        self.assertEqual(c['result']['normal']['rateStatus'], 'undetermined')
        self.assertEqual(c['result']['normal']['unmeasuredBins'], ['b1', 'b2'])
        self.assertEqual(f['results'][0]['normalizedStatus'], 'proven')

    def test_different_tools_and_profiles_stay_apart(self):
        out = register_reports([cov('a'), cov('b'), cov('a', profile='other')], 'S', 'default')
        self.assertEqual([r['tool'] for r in out['registered']['coverage']], ['a', 'b'])
        self.assertEqual(len(out['rejected']), 1)
        self.assertIn('another snapshot or profile', out['rejected'][0]['reason'])

    def test_wrong_kind_and_malformed_reports_are_rejected_not_crashing(self):
        out = register_reports([dict(kind='sim'), 'x', None, dict(cov(), bins='no'), dict(cov(), definitionDigest='')],
                               'S', 'default')
        self.assertEqual(out['registered'], dict(coverage=[], formal=[], uvm=[]))
        self.assertEqual(len(out['rejected']), 5)
        with self.assertRaises(ValueError):
            normalize_coverage(FORMAL, 'S', 'default')

    def test_unhashable_kind_is_rejected_not_crashing(self):
        out = register_reports([dict(kind=['uvm'])], 'S', 'default')
        self.assertEqual(out['registered'], dict(coverage=[], formal=[], uvm=[]))
        self.assertEqual(out['rejected'][0]['reason'], 'unknown_report_kind')

    def test_record_keeps_input_digest_scope_and_classification_per_entry(self):
        out = register_reports([cov(), FORMAL, dict(kind='uvm', snapshotId='S', profileId='default', runId='R',
                                                    runState='completed', log='')], 'S', 'default')
        c, f, u = (out['registered'][k][0]['record'] for k in ('coverage', 'formal', 'uvm'))
        self.assertEqual(len(c['inputDigest']), 64)
        self.assertNotEqual(c['inputDigest'], f['inputDigest'])
        self.assertIn('checker_result', u['unsupported'])
        self.assertFalse(c['classification']['independentAcceptance'])
        self.assertEqual(c['classification']['realToolData'], 'not_run')

    def test_rejected_report_gets_no_record(self):
        out = register_reports([dict(cov(), snapshotId='other')], 'S', 'default')
        self.assertEqual(out['registered']['coverage'], [])
        self.assertEqual(len(out['rejected']), 1)

    def test_demo_provenance_is_not_counted(self):
        self.assertFalse(normalize_coverage(dict(cov(), provenance='DEMO'), 'S', 'default')['countable'])
        self.assertFalse(normalize_coverage({k: v for k, v in cov().items() if k != 'provenance'}, 'S', 'default')['countable'])

    def test_same_run_and_digest_is_skipped_and_different_content_is_rejected(self):
        out = register_reports([cov(runId='R'), cov(runId='R'), cov(runId='R', tool='cov-b')], 'S', 'default')
        self.assertEqual(len(out['registered']['coverage']), 1)
        self.assertEqual(len(out['duplicates']), 1)
        self.assertEqual(out['rejected'][0]['reason'], 'conflicting_content_for_run')

    def test_report_without_run_id_is_not_deduplicated_and_says_so(self):
        out = register_reports([cov(), cov()], 'S', 'default')
        self.assertEqual(len(out['registered']['coverage']), 2)
        self.assertEqual(out['duplicates'], [])
        self.assertIn('dedup_without_run_id', out['registered']['coverage'][0]['record']['unsupported'])

    def test_evidence_run_state_is_looked_up_without_changing_countability(self):
        runs = {'R': ['current'], 'A': ['current', 'stale']}
        out = register_reports([cov(runId='R'), cov(runId='X'), cov(runId='A'), cov()], 'S', 'default', runs=runs)
        states = [r['record']['evidenceRun'] for r in out['registered']['coverage']]
        self.assertEqual(states, ['current', 'no_evidence_run', 'ambiguous', 'no_run_id'])
        self.assertFalse(out['registered']['coverage'][0]['record']['countable'])

    def test_counting_requires_current_versioned_artifact_binding(self):
        digest = 'a' * 64
        report = cov(runId='R', toolVersion='1', sourceArtifactId='A', sourceDigest=digest)
        run = dict(state='current', profileId='default', tool=dict(name='cov-a', version='1'),
                   provenance='imported', artifactHashes={'A': digest})
        def result(r, runs):
            return register_reports([r], 'S', 'default', runs=runs)['registered']['coverage'][0]
        self.assertTrue(result(report, {'R': [run]})['record']['countable'])
        self.assertEqual(result(report, {'R': [run]})['result']['normal']['knownCovered'], 1)
        for changed in (dict(report, toolVersion='2'), dict(report, sourceDigest='b' * 64),
                        dict(report, provenance='unrecognized'), dict(report, tool=None)):
            entry = result(changed, {'R': [run]})
            self.assertFalse(entry['record']['countable'])
            self.assertEqual(entry['result']['normal']['knownCovered'], 0)
        for runs in ({}, {'R': [dict(run, state='stale')]}, {'R': [run, run]}):
            self.assertFalse(result(report, runs)['record']['countable'])

    def test_uvm_counting_requires_current_artifact_binding(self):
        digest = 'a' * 64
        report = dict(kind='uvm', snapshotId='S', profileId='default', runId='R', runState='completed',
                      log='', provenance='imported', tool='sim', toolVersion='1',
                      sourceArtifactId='LOG', sourceDigest=digest)
        run = dict(state='current', profileId='default', tool=dict(name='sim', version='1'),
                   provenance='imported', artifactHashes={'LOG': digest})
        def record(runs):
            return register_reports([report], 'S', 'default', runs=runs)['registered']['uvm'][0]['record']
        self.assertFalse(record(None)['countable'])
        self.assertFalse(record({'R': [dict(run, state='stale')]})['countable'])
        self.assertTrue(record({'R': [run]})['countable'])

    def test_uvm_demo_provenance_is_not_counted_in_common_record(self):
        uvm = dict(kind='uvm', snapshotId='S', profileId='default', runId='R', runState='completed', log='',
                   provenance='demo')
        record = register_reports([uvm], 'S', 'default')['registered']['uvm'][0]['record']
        self.assertFalse(record['countable'])
        self.assertEqual(record['sourceProvenance'], 'demo')

    def test_formal_entries_are_grouped_by_method(self):
        method = dict(FORMAL['results'][0], method='bmc')
        report = dict(FORMAL, results=[method, dict(FORMAL['results'][0], toolStatus='timeout')])
        formal = register_reports([report], 'S', 'default')['registered']['formal'][0]
        self.assertEqual(formal['results'][0]['method'], 'bmc')
        self.assertIsNone(formal['results'][1]['method'])
        self.assertEqual(formal['countsByMethod'], {})

    def test_record_file_is_written_inside_project_only(self):
        import sael
        import model_loader
        root = Path(__file__).resolve().parents[2]
        with TemporaryDirectory() as tmp:
            project = Path(tmp) / 'fifo'
            shutil.copytree(root / 'examples/sync_fifo', project)
            model = model_loader.load(project)
            (project / 'reports.json').write_text(json.dumps([dict(cov(), snapshotId=model.snapshot_id,
                                                                    profileId=model.profile)]), encoding='utf8')
            base = ['--project', str(project), 'evidence', 'normalize', 'reports.json']
            result, code = sael.execute(sael.parse(base + ['--output', 'record.json']))
            self.assertEqual(code, 0)
            saved = json.loads((project / 'record.json').read_text(encoding='utf8'))
            self.assertEqual(saved['record'], 'record.json')
            self.assertIn('--output record.json', saved['reproduceCommand'])
            with self.assertRaises(ValueError):
                sael.execute(sael.parse(base + ['--output', '../escape.json']))
            with self.assertRaises(ValueError):
                sael.execute(sael.parse(base + ['--output', 'reports.json']))
            self.assertFalse((Path(tmp) / 'escape.json').exists())


if __name__ == '__main__':
    unittest.main()
