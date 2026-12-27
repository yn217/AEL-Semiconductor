"""Exercise the isolated #192 verification entry without changing project sources."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
CHECK = ROOT / 'tests/contracts/check_soc_bridge_boundary.py'
CANDIDATE = ROOT / 'tests/contracts/soc-eval-bridge-candidate.json'


class BridgeBoundaryCli(unittest.TestCase):
    def run_candidate(self, path):
        proc = subprocess.run([sys.executable, '-B', str(CHECK), '--candidate', str(path)], cwd=ROOT,
                              capture_output=True, text=True, timeout=30)
        return proc.returncode, json.loads(proc.stdout)

    def test_control_and_independent_single_faults(self):
        code, result = self.run_candidate(CANDIDATE)
        self.assertEqual((code, result['status'], result['rtlExecution'], result['formalContract']),
                         (0, 'candidate_checked', 'not_run', 'not_adopted'))
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / 'candidate.json'
            for fault, finding in [('width', 'boundary_mismatch:BR-CDC-REQ'),
                                   ('reset', 'reset_order_mismatch'), ('credit', 'credit_total_mismatch')]:
                candidate = json.loads(CANDIDATE.read_text('utf8'))
                if fault == 'width':
                    candidate['boundaries'][1]['outputWidth'] = 32
                elif fault == 'reset':
                    candidate['resetPredecessors']['r_arb'].pop()
                else:
                    candidate['creditTotals']['0'] = 8
                path.write_text(json.dumps(candidate), 'utf8')
                code, result = self.run_candidate(path)
                self.assertEqual((code, result['status']), (1, 'invalid'))
                self.assertIn(finding, result['findings'])


if __name__ == '__main__':
    unittest.main()
