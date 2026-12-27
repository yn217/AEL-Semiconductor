"""Opt-in execution of the IP assertions with their existing RTL smoke stimuli.

Requires Verilator with --timing and --assert support. This checks the bound
properties; it does not constitute independent review or formal proof.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
CASES = {
    'axi_write_arbiter': (('axi_write_arbiter.sv',), ''),  # SVA file already binds itself
    'noc_credit': (('noc_credit.sv', 'noc_input_fifo.sv', 'noc_vc_arbiter.sv', 'noc_packet_owner.sv',
                    'noc_credit_counter.sv', 'noc_output_mux.sv'),
                   'bind noc_credit noc_credit_sva #(.C(C)) u_sva (.*, .credit(credit), .owner_valid(owner_valid), .owner_src(owner_src));'),
    'l2_mshr': (('l2_mshr.sv', 'l2_mshr_req_ctrl.sv', 'l2_mshr_table.sv',
                 'l2_mshr_refill_ctrl.sv', 'l2_mshr_resp_ctrl.sv'),
                'bind l2_mshr l2_mshr_sva #(.ID_W(ID_W), .DATA_W(DATA_W), .E_W(E_W), .LINE_W(LINE_W)) u_sva (.*);'),
}


@unittest.skipUnless(shutil.which('verilator'), 'Verilator is required for SVA execution')
class IpSvaTest(unittest.TestCase):
    def check_ip(self, name):
        modules, bind = CASES[name]
        with tempfile.TemporaryDirectory() as tmp:
            root = ROOT / 'examples' / name
            binding = Path(tmp) / 'binding.sv'
            binding.write_text(bind + '\n', encoding='utf8')
            top = name + '_smoke_tb'
            sources = [str(root / 'rtl' / module) for module in modules]
            sources += [str(root / 'verif' / (name + '_sva.sv')), str(binding),
                        str(root / 'verif' / (top + '.sv'))]
            defines = ['+define+NOC_ALLOW_INVALID_RETURN'] if name == 'noc_credit' else []
            build = subprocess.run(['verilator', '--binary', '--timing', '--assert', *defines, '--top-module', top,
                                    '--Mdir', str(Path(tmp) / 'obj_dir'), '-o', 'sim', *sources],
                                   cwd=tmp, capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            run = subprocess.run([str(Path(tmp) / 'obj_dir/sim')], cwd=tmp, capture_output=True,
                                 text=True, timeout=300)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn('PASS', run.stdout)

    def test_axi_write_arbiter(self):
        self.check_ip('axi_write_arbiter')

    def test_noc_credit(self):
        self.check_ip('noc_credit')

    def test_l2_mshr(self):
        self.check_ip('l2_mshr')


if __name__ == '__main__':
    unittest.main()
