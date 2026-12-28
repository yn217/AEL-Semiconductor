"""Infrastructure and reference failures cannot count as fault detections."""
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from run_fifo_decisions import run


class RuntimeFailureTest(unittest.TestCase):
    def test_version_probe_failures_do_not_start_simulation(self):
        outcomes = (FileNotFoundError('missing executable'), subprocess.TimeoutExpired('verilator', 30),
                    SimpleNamespace(returncode=2, stdout='', stderr='version failed'),
                    SimpleNamespace(returncode=0, stdout='', stderr=''))
        for outcome in outcomes:
            with self.subTest(outcome=repr(outcome)):
                with patch('run_fifo_decisions.subprocess.run',
                           side_effect=[outcome]), \
                     patch('run_fifo_decisions.execution_environment', return_value={}):
                    report = run('verilator', 'make', mutation_ids=['DATA-ORDER'])
                self.assertFalse(report['passed'])
                self.assertEqual(report['notRun'], ['data-order-mutant'])
                self.assertEqual(report['results'][0]['infrastructureFailure']['stage'], 'version')
                self.assertEqual(report['results'][0]['commands'], [['verilator', '--version']])

    def test_failed_reference_stops_before_mutations(self):
        calls = []

        def execute(command, **kwargs):
            calls.append(command)
            if '--version' in command:
                return SimpleNamespace(returncode=0, stdout='Verilator 5.052', stderr='')
            return SimpleNamespace(returncode=1, stdout='', stderr='reference failed')

        with patch('run_fifo_decisions.subprocess.run', side_effect=execute), \
             patch('run_fifo_decisions.execution_environment', return_value={}):
            report = run('verilator', 'make', mutation_ids=['DATA-ORDER'])
        self.assertFalse(report['passed'])
        self.assertEqual(report['notRun'], ['data-order-mutant'])
        self.assertEqual(len(calls), 2)
        self.assertEqual(report['results'][0]['infrastructureFailure']['stage'], 'build')
        self.assertIsNone(report['results'][0]['exitCode'])

    def test_timeout_is_not_a_successful_control(self):
        def execute(command, **kwargs):
            if '--version' in command:
                return SimpleNamespace(returncode=0, stdout='Verilator 5.052', stderr='')
            if '--cc' in command or '-C' in command:
                return SimpleNamespace(returncode=0, stdout='', stderr='')
            raise subprocess.TimeoutExpired(command, 60)

        with patch('run_fifo_decisions.subprocess.run', side_effect=execute):
            report = run('verilator', 'make', sva_control_cases=['write-hold'])
        self.assertFalse(report['passed'])
        self.assertEqual(report['notRun'], ['sva-write-hold-control'])
        self.assertEqual(report['results'][0]['infrastructureFailure']['stage'], 'simulation')

    def test_incomplete_reference_output_stops_controls(self):
        def execute(command, **kwargs):
            if '--version' in command:
                return SimpleNamespace(returncode=0, stdout='Verilator 5.052', stderr='')
            return SimpleNamespace(returncode=0, stdout='', stderr='')

        with patch('run_fifo_decisions.subprocess.run', side_effect=execute), \
             patch('run_fifo_decisions.execution_environment', return_value={}):
            report = run('verilator', 'make', sva_control_cases=['write-hold'])
        self.assertFalse(report['passed'])
        self.assertEqual(report['notRun'], ['sva-write-hold-control'])
        self.assertEqual([r['mode'] for r in report['results']], ['baseline'])

    def test_coverage_build_failure_reports_missing_coverage(self):
        def execute(command, **kwargs):
            if '--version' in command:
                return SimpleNamespace(returncode=0, stdout='Verilator 5.052', stderr='')
            return SimpleNamespace(returncode=2, stdout='', stderr='build failed')

        with patch('run_fifo_decisions.subprocess.run', side_effect=execute):
            report = run('verilator', 'make', sva_coverage=True)
        self.assertFalse(report['passed'])
        self.assertFalse(report['svaAntecedentCoverage']['passed'])


if __name__ == '__main__':
    unittest.main()
