"""Exercise the isolated #192 verification entry without changing project sources."""
import json
from pathlib import Path
import subprocess
import sys
import shutil
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
CHECK = ROOT / 'tests/contracts/check_soc_bridge_boundary.py'
CANDIDATE = ROOT / 'tests/contracts/soc-eval-bridge-candidate.json'
sys.path.insert(0, str(ROOT / 'tests/contracts'))
import soc_bridge_ip_inspection as inspection


class BridgeBoundaryCli(unittest.TestCase):
    def run_candidate(self, path):
        proc = subprocess.run([sys.executable, '-B', str(CHECK), '--candidate', str(path)], cwd=ROOT,
                              capture_output=True, text=True, timeout=30)
        return proc.returncode, json.loads(proc.stdout)

    def test_control_and_independent_single_faults(self):
        code, result = self.run_candidate(CANDIDATE)
        self.assertEqual((code, result['status'], result['rtlExecution'], result['formalContract']),
                         (0, 'candidate_checked', 'not_run', 'not_adopted'))
        self.assertEqual(result['ipBoundaryInspection']['findings'], [])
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

    def test_source_port_fault_is_detected_without_changing_ip(self):
        oracle = json.loads((ROOT / 'tests/contracts/soc-eval-bridge-port-oracle.json').read_text('utf8'))
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            for module in oracle['modules']:
                relative = Path('examples') / module / 'rtl' / (module + '.sv')
                (root / relative).parent.mkdir(parents=True)
                shutil.copyfile(ROOT / relative, root / relative)
            self.assertEqual(inspection.check_ports(root, oracle)['findings'], [])
            noc = root / 'examples/noc_credit/rtl/noc_credit.sv'
            source = noc.read_text('utf8')
            self.assertIn('localparam int D_W = 64', source)
            noc.write_text(source.replace('localparam int D_W = 64', 'localparam int D_W = 63', 1), 'utf8')
            fifo = root / 'examples/async_fifo/rtl/async_fifo.sv'
            source = fifo.read_text('utf8')
            fifo.write_text(source.replace('[WIDTH-1:0] wr_data', '[WIDTH-2:0] wr_data', 1), 'utf8')
            findings = inspection.check_ports(root, oracle)['findings']
            self.assertIn('ip_port_mismatch:noc_credit:default:out_data', findings)
            self.assertIn('ip_port_mismatch:async_fifo:default:wr_data', findings)
            self.assertIn('ip_port_mismatch:async_fifo:candidate:wr_data', findings)


if __name__ == '__main__':
    unittest.main()
