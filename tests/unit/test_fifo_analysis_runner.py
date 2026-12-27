import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from run_fifo_decisions import ANALYSIS_MODULE, ANALYSIS_TESTS, write_split_logs
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_fifo_mutation_matrix import ANALYSIS


class AnalysisRunnerTest(unittest.TestCase):
    def test_runner_covers_every_analysis_mutation_test_that_exists(self):
        source = (Path(__file__).resolve().parents[1] / (ANALYSIS_MODULE.replace('.', '/') + '.py')).read_text(encoding='utf8')
        listed = {(mode, name.split('.')[1]) for mode, name in ANALYSIS_TESTS if mode != 'baseline'}
        expected = {(mut, test) for mut, tests in ANALYSIS.items() for test in tests}
        self.assertEqual(listed, expected)
        for _, name in ANALYSIS_TESTS:
            self.assertIn('def ' + name.split('.')[1] + '(', source)
        self.assertTrue(any(mode == 'baseline' for mode, _ in ANALYSIS_TESTS))

    def test_split_logs_separate_normal_from_fault(self):
        report = dict(platform='P', results=[dict(mode='baseline', passed=True), dict(mode='MUT-01', passed=True)],
                      analysis=dict(results=[dict(mode='baseline', kind='control', passed=True),
                                             dict(mode='MUT-09', kind='fault', passed=True)]))
        with tempfile.TemporaryDirectory() as tmp:
            write_split_logs(report, Path(tmp) / 'logs')
            normal = json.loads((Path(tmp) / 'logs/normal-operation-log.json').read_text('utf8'))['entries']
            fault = json.loads((Path(tmp) / 'logs/fault-operation-log.json').read_text('utf8'))['entries']
        self.assertEqual({e['mode'] for e in normal}, {'baseline'})
        self.assertEqual({e['mode'] for e in fault}, {'MUT-01', 'MUT-09'})

    def test_split_logs_without_analysis_section(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_split_logs(dict(results=[dict(mode='MUT-02', passed=False)]), Path(tmp))
            fault = json.loads((Path(tmp) / 'fault-operation-log.json').read_text('utf8'))['entries']
            normal = json.loads((Path(tmp) / 'normal-operation-log.json').read_text('utf8'))['entries']
        self.assertEqual(len(fault), 1)
        self.assertEqual(normal, [])


if __name__ == '__main__':
    unittest.main()
