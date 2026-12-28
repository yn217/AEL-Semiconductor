"""Reproduce the recorded FIFO decision vectors and fault controls on the current tree."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tests'))
import run_fifo_decisions as decisions

RECORD = ROOT / 'evidence/core/fifo-mutations.json'
FAULTS = ['data-order-mutant', *(name for name, *_ in decisions.MUTATIONS)]


class CompareTests(unittest.TestCase):
    """Isolated controls for the comparison itself, without a simulator."""

    def setUp(self):
        self.recorded = json.loads(RECORD.read_text(encoding='utf8'))
        self.fresh = copy.deepcopy(self.recorded)

    def test_recorded_record_covers_24_rows_and_9_faults(self):
        modes = [r['mode'] for r in self.recorded['results']]
        self.assertEqual(modes, ['baseline', *FAULTS])
        baseline = self.recorded['results'][0]['observations']
        self.assertEqual(len([o for o in baseline if o.startswith('ROW_PASS ')]), 24)
        for result in self.recorded['results'][1:]:
            self.assertTrue(decisions.first_failure(result), result['mode'])

    def test_identical_run_is_reproduced(self):
        self.assertEqual(decisions.compare(self.fresh, self.recorded), [])

    def test_changed_first_failure_is_not_reproduced(self):
        result = self.fresh['results'][3]
        index = result['observations'].index(decisions.first_failure(result))
        result['observations'][index] = 'FAIL VP-FIFO-003-01 cycle 20: pointers'
        self.assertEqual(decisions.compare(self.fresh, self.recorded), [result['mode'] + ': first failure differs'])

    def test_missing_row_and_missing_fault_are_not_reproduced(self):
        self.fresh['results'][0]['observations'].pop(0)
        self.fresh['results'].pop()
        self.assertEqual(decisions.compare(self.fresh, self.recorded),
                         ['missing mode: MUT-08', 'baseline: observations differ'])

    def test_fault_that_stops_failing_is_not_reproduced(self):
        result = self.fresh['results'][2]
        result.update(passed=False, exitCode=0, observations=[])
        self.assertIn(result['mode'] + ': not passed in both runs', decisions.compare(self.fresh, self.recorded))

    def test_sva_run_is_not_compared_with_fault_record(self):
        self.fresh['svaEnabled'] = True
        self.assertEqual(decisions.compare(self.fresh, self.recorded), ['svaEnabled differs'])

    def test_duplicate_modes_are_not_silently_overwritten(self):
        self.fresh['results'].append(copy.deepcopy(self.fresh['results'][0]))
        self.assertIn('fresh: duplicate mode', decisions.compare(self.fresh, self.recorded))

    def test_structured_rows_are_compared_when_recorded(self):
        self.recorded['decisionRows'] = [{'id': 'ROW-1', 'observed': {'wr_accept': 1}}]
        self.fresh['decisionRows'] = [{'id': 'ROW-1', 'observed': {'wr_accept': 0}}]
        self.assertEqual(decisions.compare(self.fresh, self.recorded), ['decisionRows differs'])

    def test_baseline_requires_each_named_result(self):
        rows = json.loads(decisions.ORACLE.read_text(encoding='utf8'))['rows']
        from run_fifo_sim import CASES
        observed = [dict(expected=row['expected'], observed=row['expected']) for row in rows]
        lines = (['ROW_PASS ' + row['id'] for row in rows]
                 + ['CP_PASS VP-FIFO-001-01 CP-01'] + ['CASE_PASS ' + case for case in CASES])
        self.assertTrue(decisions.baseline_passed(rows, observed, '\n'.join(lines), 0))
        lines[-1] = lines[-2]
        self.assertFalse(decisions.baseline_passed(rows, observed, '\n'.join(lines), 0))
        self.assertFalse(decisions.baseline_passed(rows, observed, '\n'.join(lines), 1))

    def test_sva_coverage_preserves_raw_evidence_and_detects_unreached(self):
        raw = (ROOT / 'evidence/core/fifo-c143/fifo_sva_coverage.dat').read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'coverage.dat'
            self.assertFalse(decisions.antecedent_coverage(path)['passed'])
            path.write_bytes(raw)
            coverage = decisions.antecedent_coverage(path)
            self.assertTrue(coverage['passed'])
            self.assertEqual(len(coverage['counts']), 14)
            self.assertEqual(coverage['rawSha256'], decisions.sha256(raw).hexdigest())
            lines = raw.splitlines(keepends=True)
            index = next(i for i, line in enumerate(lines) if b'c_sael_a_full_reject' in line)
            lines[index] = lines[index].rsplit(b' ', 1)[0] + b' 0\n'
            path.write_bytes(b''.join(lines))
            uncovered = decisions.antecedent_coverage(path)
            self.assertFalse(uncovered['passed'])
            self.assertIn('a_full_reject', uncovered['unreached'])

    def test_sva_coverage_has_its_own_log_and_compares_counts(self):
        coverage = dict(metric='posedge_antecedent_hits', counts={'a_reset': 1}, unreached=[], passed=True)
        report = dict(self.recorded, svaAntecedentCoverage=coverage)
        fresh = copy.deepcopy(report)
        fresh['svaAntecedentCoverage']['counts']['a_reset'] = 2
        self.assertEqual(decisions.compare(fresh, report), ['svaAntecedentCoverage.counts differs'])
        with tempfile.TemporaryDirectory() as tmp:
            decisions.write_split_logs(report, Path(tmp))
            saved = json.loads((Path(tmp) / 'sva-antecedent-log.json').read_text(encoding='utf8'))
            self.assertEqual(saved['coverage'], coverage)

    def test_verilator_version_comparison_is_explicit_without_claiming_compatibility(self):
        same = decisions.version_comparison('Verilator 5.052 2025-01-01')
        self.assertEqual((same['actualVersion'], same['comparison']), ('5.052', 'same'))
        other = decisions.version_comparison('Verilator 5.034 2025-01-01')
        self.assertEqual((other['actualVersion'], other['comparison']), ('5.034', 'different'))
        self.assertEqual(other['compatibility'], 'requires execution evidence')
        self.assertEqual(decisions.version_comparison('unknown build')['comparison'], 'unknown')

    def test_environment_handles_missing_git(self):
        from unittest.mock import patch
        with patch.object(decisions.subprocess, 'run', side_effect=FileNotFoundError):
            environment = decisions.execution_environment()
        self.assertIsNone(environment['gitHead'])
        self.assertIsNone(environment['trackedChanges'])
        self.assertTrue(environment['python'])
        self.assertTrue(environment['platform'])

    def test_digest_accepts_line_endings_only(self):
        data = decisions.ORACLE.read_bytes().replace(b'\r\n', b'\n')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'oracle.json'
            path.write_bytes(data)
            crlf = decisions.sha256(data.replace(b'\n', b'\r\n')).hexdigest()
            self.assertEqual(decisions.digest_match(decisions.sha256(data).hexdigest(), path), 'raw')
            self.assertEqual(decisions.digest_match(crlf, path), 'line_endings_only')
            path.write_bytes(data.replace(b'"wr_accept": 1', b'"wr_accept": 0', 1))
            self.assertEqual(decisions.digest_match(crlf, path), 'mismatch')

    def test_review_packet_hands_rows_to_a_person(self):
        report = dict(oracleSha256='0' * 64, oracleLfSha256='1' * 64, rtlLfSha256='2' * 64, tool='tool')
        packet = decisions.review_packet(report)
        self.assertEqual(packet['state'], 'awaiting_independent_review')
        self.assertIsNone(packet['reviewer'])
        self.assertIsNone(packet['decision'])
        self.assertEqual(len(packet['rows']), 24)
        self.assertEqual({row['reviewState'] for row in packet['rows']}, {'unreviewed'})


@unittest.skipUnless(shutil.which('verilator') and shutil.which('make'), 'Verilator and make are required')
class ReproductionTests(unittest.TestCase):
    """Run the actual runner entry point against the recorded result."""

    def test_current_tree_reproduces_recorded_rows_and_faults(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            process = subprocess.run(
                [sys.executable, str(ROOT / 'tests/run_fifo_decisions.py'), '--mutations',
                 '--compare', str(RECORD), '--report', str(out / 'report.json'),
                 '--log-dir', str(out / 'logs'), '--review-packet', str(out / 'review.json')],
                capture_output=True, text=True, timeout=900)
            self.assertEqual(process.returncode, 0, process.stdout[-4000:] + process.stderr[-4000:])
            report = json.loads((out / 'report.json').read_text(encoding='utf8'))
            self.assertFalse(report['svaEnabled'])
            self.assertEqual(report['reproduction']['differences'], [])
            self.assertTrue(report['reproduction']['reproduced'])
            # Normal and fault controls are written to separate logs (write_split_logs).
            normal = json.loads((out / 'logs/normal-operation-log.json').read_text(encoding='utf8'))['entries']
            fault = json.loads((out / 'logs/fault-operation-log.json').read_text(encoding='utf8'))['entries']
            self.assertEqual([e['mode'] for e in normal], ['baseline'])
            self.assertEqual(sum(o.startswith('ROW_PASS ') for o in normal[0]['observations']), 24)
            self.assertFalse([o for o in normal[0]['observations'] if o.startswith('FAIL ')])
            self.assertEqual([e['mode'] for e in fault], FAULTS)
            for entry in fault:
                self.assertTrue(entry['passed'] and entry['exitCode'] == 1, entry['mode'])
            packet = json.loads((out / 'review.json').read_text(encoding='utf8'))
            self.assertEqual(packet['state'], 'awaiting_independent_review')
            self.assertEqual(packet['oracleLfSha256'], report['oracleLfSha256'])


if __name__ == '__main__':
    unittest.main()
