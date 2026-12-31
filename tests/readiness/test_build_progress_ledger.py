import copy
import json
import sys
import tempfile
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.build_progress_ledger import build, main  # noqa: E402


def sandbox(folder, links=None, mutate=None):
    root = Path(folder)
    matrix = json.loads((ROOT / 'docs/readiness-trace-matrix.json').read_text(encoding='utf8'))
    if mutate:
        mutate(matrix)
    (root / 'docs').mkdir()
    (root / 'docs/readiness-trace-matrix.json').write_text(json.dumps(matrix), encoding='utf8')
    (root / 'management/requirements').mkdir(parents=True)
    (root / 'management/requirements/evidence-links.json').write_text(
        json.dumps({'entries': links or []}), encoding='utf8')
    (root / 'impl.py').write_text('', encoding='utf8')
    (root / 'test_impl.py').write_text('', encoding='utf8')
    return root


def state_of(out, iid):
    return next(r['state'] for r in out['ledger']['rows'] if r['id'] == iid)


class ProgressLedgerTests(unittest.TestCase):
    def test_external_paths_cannot_promote_progress(self):
        from tools.build_progress_ledger import item_state
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / 'checkout'
            root.mkdir()
            outside = Path(d) / 'outside.py'
            outside.write_text('pass', encoding='utf8')
            entry = {'_id': 'R', 'implementation': {'files': ['../outside.py'], 'completeness': 'complete'},
                     'tests': [{'path': str(outside), 'command': 'run', 'result': 'pass'}]}
            problems = []
            self.assertEqual(item_state(entry, root, problems), '未着手')
            self.assertTrue(problems)

    def test_relocation_chains_and_cycles(self):
        from tools.build_progress_ledger import evidence_path_map
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / 'inventory').mkdir()
            ledger = root / 'inventory/dir02-spec-moves.json'
            entries = [{'old_path': 'a', 'new_path': 'b'}, {'old_path': 'b', 'new_path': 'c'}]
            ledger.write_text(json.dumps({'entries': entries}), encoding='utf8')
            self.assertEqual(evidence_path_map(root)['a'], 'c')
            entries.append({'old_path': 'c', 'new_path': 'a'})
            ledger.write_text(json.dumps({'entries': entries}), encoding='utf8')
            with self.assertRaisesRegex(ValueError, 'cyclic'):
                evidence_path_map(root)

    def test_legacy_evidence_resolves_to_moved_implementation_and_test(self):
        from tools.build_progress_ledger import evidence_path_map, item_state
        with tempfile.TemporaryDirectory() as d:
            root = sandbox(d)
            (root / 'inventory').mkdir()
            (root / 'inventory/dir06-batch-moves.json').write_text(json.dumps({'entries': [
                {'old_path': 'test_old.py', 'new_path': 'unit/test_new.py'}]}), encoding='utf8')
            (root / 'tests/unit').mkdir(parents=True)
            (root / 'tests/unit/test_new.py').write_text('', encoding='utf8')
            entry = {'_id': 'REM-001', 'implementation': {'files': ['impl.py'], 'completeness': 'complete'},
                     'tests': [{'path': 'tests/test_old.py', 'command': 'run', 'result': 'pass'}]}
            problems = []
            self.assertEqual(item_state(entry, root, problems, evidence_path_map(root)), '試験合格')
            self.assertEqual(problems, [])

    def test_real_matrix_denominators_and_unclassified(self):
        out, problems, findings = build(ROOT)
        k = out['summary']['kinds']
        self.assertEqual([k[x]['denominator'] for x in ('要求', '受入', 'DEV', 'REM')], [48, 96, 20, 55])
        self.assertEqual(out['summary']['totalUniqueIds'], 219)
        self.assertEqual(len(k['要求']['unclassified']), 1)
        self.assertGreater(k['要求']['byState']['部分'], 0)
        self.assertEqual(k['要求']['byState']['未着手'] + k['要求']['byState']['部分'], 48)
        self.assertEqual(problems, [])
        self.assertEqual([f['kind'] for f in findings], ['unclassified-scope'])

    def test_real_evidence_produces_non_initial_states(self):
        out, problems, _ = build(ROOT)
        rem = out['summary']['kinds']['REM']['byState']
        self.assertEqual(problems, [])
        self.assertEqual([state_of(out, i) for i in ('REM-009', 'REM-036', 'REM-021', 'REM-001')],
                         ['試験合格', '部分', '実装', '未着手'])
        self.assertEqual(rem['試験合格'] + rem['部分'] + rem['実装'] + rem['未着手'], 55)
        self.assertGreater(rem['試験合格'], 0)
        self.assertEqual(rem['受入完了'], 0)

    def test_real_evidence_links_point_to_existing_files_with_commands(self):
        from tools.build_progress_ledger import evidence_path_map
        paths = evidence_path_map(ROOT)
        links = json.loads((ROOT / 'management/requirements/evidence-links.json').read_text(encoding='utf8'))
        self.assertTrue(links['entries'])
        for e in links['entries']:
            for f in e['implementation']['files']:
                self.assertTrue((ROOT / paths.get(f, f)).is_file(), f)
            for t in e['tests']:
                self.assertTrue((ROOT / paths.get(t['path'], t['path'])).is_file(), t['path'])
                self.assertTrue(t['command'])
                self.assertIn(t['result'], ('pass', 'not_run', 'fail'))

    def test_broken_real_link_demotes_and_reports(self):
        with tempfile.TemporaryDirectory() as d:
            links = [{'id': 'REM-009', 'implementation': {'files': ['source_index.py', 'gone.py'], 'completeness': 'complete'}}]
            root = sandbox(d, links)
            (root / 'source_index.py').write_text('', encoding='utf8')
            out, problems, _ = build(root)
            self.assertEqual(state_of(out, 'REM-009'), '未着手')
            self.assertEqual([p['path'] for p in problems], ['gone.py'])

    def test_dir07_ledger_matches_files(self):
        from tools.build_progress_ledger import OUTPUTS
        led = json.loads((ROOT / 'inventory/dir07-management.json').read_text(encoding='utf8'))
        paths = [e['new_path'] for e in led['entries']]
        self.assertEqual(len(paths), len(set(paths)))
        for p in paths:
            self.assertTrue((ROOT / p).is_file(), p)
        self.assertTrue(set(OUTPUTS) <= set(paths))
        self.assertTrue({'tools/build_progress_ledger.py', 'management/requirements/evidence-links.json'} <= set(paths))
        self.assertTrue(all(e['old_path'] is None for e in led['entries']))

    def test_generated_files_are_current(self):
        self.assertEqual(main(['--root', str(ROOT), '--check']), 0)

    def test_state_promotion_requires_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            test_ok = {'path': 'test_impl.py', 'command': 'python test_impl.py', 'result': 'pass'}
            links = [
                {'id': 'PRD-001', 'implementation': {'files': ['impl.py'], 'completeness': 'partial'}},
                {'id': 'PRD-002', 'implementation': {'files': ['impl.py'], 'completeness': 'complete'}},
                {'id': 'PRD-003', 'implementation': {'files': ['impl.py'], 'completeness': 'complete', 'author': 'a'},
                 'tests': [test_ok]},
                {'id': 'PRD-004', 'implementation': {'files': ['impl.py'], 'completeness': 'complete', 'author': 'a'},
                 'tests': [test_ok], 'acceptance': {'reviewer': 'b', 'decision': 'approved'}},
                {'id': 'PRD-005', 'implementation': {'files': ['impl.py'], 'completeness': 'complete', 'author': 'a'},
                 'tests': [test_ok], 'acceptance': {'reviewer': 'a', 'decision': 'approved'}},
                {'id': 'PRD-006', 'implementation': {'files': ['impl.py'], 'completeness': 'complete'},
                 'tests': [{'path': 'test_impl.py', 'command': 'x', 'result': 'not_run'}]},
            ]
            out, problems, _ = build(sandbox(d, links))
            got = [state_of(out, f'PRD-00{i}') for i in range(1, 7)]
            self.assertEqual(got, ['部分', '実装', '試験合格', '受入完了', '試験合格', '実装'])
            self.assertEqual(len(problems), 1)

    def test_missing_file_demotes(self):
        with tempfile.TemporaryDirectory() as d:
            links = [{'id': 'PRD-001', 'implementation': {'files': ['nope.py'], 'completeness': 'complete'}}]
            out, problems, _ = build(sandbox(d, links))
            self.assertEqual(state_of(out, 'PRD-001'), '未着手')
            self.assertEqual(problems[0]['problem'], 'implementation file missing')

    def test_related_evidence_and_unknown_author_cannot_approve(self):
        with tempfile.TemporaryDirectory() as d:
            links = [{'id': 'DEV-005', 'implementation': {'files': ['impl.py'], 'completeness': 'complete'},
                      'tests': [{'path': 'test_impl.py', 'command': 'python test_impl.py', 'result': 'pass'}],
                      'issues': [16], 'acceptance': {'reviewer': 'reviewer', 'decision': 'approved'}}]
            out, problems, _ = build(sandbox(d, links))
            self.assertEqual(state_of(out, 'DEV-005'), '試験合格')
            self.assertTrue(problems)
            row = next(r for r in out['ledger']['rows'] if r['id'] == 'PRD-001')
            self.assertIn('DEV-005', [r['id'] for r in row['relatedEvidence']])
            self.assertEqual(row['state'], '未着手')

    def test_scenario_design_is_not_execution_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            root = sandbox(d)
            path = root / 'tests/contracts/workbench-scenarios.json'
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({'scenarios': [{'id': 'SC-1', 'covers': ['AT-001', 'UNKNOWN']}]}) , encoding='utf8')
            out, _, _ = build(root)
            row = next(r for r in out['ledger']['rows'] if r['id'] == 'AT-001')
            self.assertEqual(row['state'], '未着手')
            self.assertEqual(row['designEvidence'][0]['state'], 'design_only')
            self.assertEqual(out['audit']['unmatchedDesignRefs'], [{'id': 'UNKNOWN', 'scenarios': ['SC-1']}])

    def test_duplicates_and_dangling_are_reported_not_double_counted(self):
        def mutate(m):
            m['requirements'].append(copy.deepcopy(m['requirements'][0]))
            m['requirements'][1]['acceptanceRefs'] = ['AT-999']
        with tempfile.TemporaryDirectory() as d:
            out, _, findings = build(sandbox(d, [{'id': 'ZZZ-1'}], mutate))
            kinds = sorted(f['kind'] for f in findings)
            self.assertIn('duplicate-id', kinds)
            self.assertIn('dangling-ref', kinds)
            self.assertIn('link-entry-for-unknown-id', kinds)
            self.assertEqual(out['summary']['kinds']['要求']['denominator'], 48)

    def test_check_detects_stale(self):
        with tempfile.TemporaryDirectory() as d:
            root = sandbox(d)
            self.assertEqual(main(['--root', str(root)]), 0)
            self.assertEqual(main(['--root', str(root), '--check']), 0)
            (root / 'management/progress/progress-summary.md').write_text('x', encoding='utf8')
            self.assertEqual(main(['--root', str(root), '--check']), 1)


if __name__ == '__main__':
    unittest.main()
