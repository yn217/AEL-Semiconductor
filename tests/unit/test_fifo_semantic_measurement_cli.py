"""Run the candidate-only measurement against the actual pinned FIFO source."""
from importlib.util import find_spec
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


@unittest.skipUnless(find_spec('pyslang') and shutil.which('git'), 'pyslang and Git are required')
class SemanticMeasurementCliTest(unittest.TestCase):
    def test_real_candidate_measurement_keeps_misses_and_pending_states(self):
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / 'measurement.json'
            process = subprocess.run([sys.executable, '-B', str(ROOT / 'tools/measure_fifo_semantic_trace.py'),
                                      '--report', str(report)], cwd=ROOT, capture_output=True, text=True, timeout=60)
            self.assertEqual(process.returncode, 0, process.stderr)
            result = json.loads(report.read_text(encoding='utf8'))
        measurement = result['measurement']
        self.assertTrue(measurement['cases']['F01']['score']['atK']['5']['complete'])
        self.assertFalse(measurement['cases']['F04']['score']['atK']['20']['complete'])
        self.assertEqual(measurement['cases']['F09']['status'], 'excluded')
        self.assertEqual(measurement['canonicalCount'], 0)
        self.assertEqual(measurement['traceStates']['approved'], 0)
        self.assertFalse(measurement['approved'])
        self.assertIn('tools/measure_fifo_semantic_trace.py', result['inputSha256'])


if __name__ == '__main__':
    unittest.main()
