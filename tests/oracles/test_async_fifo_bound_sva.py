"""Run the bound FIFO assertions and independent queue oracle on the same RTL.

Requires Verilator with timing and assertion support. Set SAEL_RTL_LOG_DIR to
retain raw simulator/build logs and the input/version manifest outside source.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tests/oracles'))
from test_async_fifo_rtl_oracle import RTL, TB, SCENARIOS, parse_trace, oracle

SVA = ROOT / 'examples/async_fifo/verif/async_fifo_sva.sv'
RESET_SVA = ROOT / 'tests/fixtures/async_fifo_reset_cdc_sva.sv'


@unittest.skipUnless(shutil.which('verilator'), 'Verilator is required for bound SVA execution')
class BoundSvaOracleTest(unittest.TestCase):
    def run_case(self, fault=False):
        original = RTL.read_text(encoding='utf8')
        before, after = 'wq2_rgray <= wq1_rgray;', 'wq2_rgray <= rgray;'
        self.assertEqual(original.count(before), 1)
        source = original.replace(before, after) if fault else original
        label = 'first_stage_bypass' if fault else 'normal'
        version = subprocess.run(['verilator', '--version'], capture_output=True, text=True, check=True).stdout.strip()
        manifest = dict(case=label, verilator=version,
                        sha256={str(p.relative_to(ROOT)).replace('\\', '/'): hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in (RTL, SVA, RESET_SVA, TB)},
                        faultTransform=dict(before=before, after=after) if fault else None)
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            rtl = work / 'async_fifo.sv'
            rtl.write_text(source, encoding='utf8')
            manifest['compiledRtlSha256'] = hashlib.sha256(rtl.read_bytes()).hexdigest()
            cmd = ['verilator', '--binary', '--timing', '--assert', '-Wno-ZERODLY',
                   '--top-module', 'async_fifo_trace_tb', '--Mdir', str(work / 'obj_dir'),
                   '-o', 'sim', str(rtl), str(TB), str(SVA), str(RESET_SVA)]
            manifest['buildCommand'] = cmd
            build = subprocess.run(cmd, capture_output=True, text=True, cwd=work, timeout=180)
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            outputs = []
            for scenario, args in SCENARIOS.items():
                run = subprocess.run([str(work / 'obj_dir/sim'), *args], capture_output=True, text=True,
                                     cwd=work, timeout=120)
                outputs.append(dict(scenario=scenario, args=args, code=run.returncode,
                                    stdout=run.stdout, stderr=run.stderr))
            if os.environ.get('SAEL_RTL_LOG_DIR'):
                dest = Path(os.environ['SAEL_RTL_LOG_DIR'])
                dest.mkdir(parents=True, exist_ok=True)
                (dest / (label + '_bound_sva.json')).write_text(json.dumps(
                    dict(manifest=manifest, buildLog=build.stdout + build.stderr, runs=outputs),
                    indent=2, ensure_ascii=False), encoding='utf8')
        return outputs

    def test_normal_bound_assertions_and_queue(self):
        for run in self.run_case():
            with self.subTest(run['scenario']):
                self.assertEqual(run['code'], 0, run['stdout'] + run['stderr'])
                self.assertIn('DONE', run['stdout'])
                result = oracle.evaluate(parse_trace(run['stdout']))
                self.assertEqual(result.verdict(), 'pass', result.findings[:3])
                self.assertGreater(result.checked['FW'], 0)
                self.assertGreater(result.checked['FR'], 0)

    def test_first_stage_bypass_rejected_by_bound_assertion(self):
        runs = self.run_case(fault=True)
        self.assertTrue(any(r['code'] != 0 and 'a_read_sync' in r['stdout'] + r['stderr'] for r in runs),
                        'synchronizer bypass was not rejected by the bound SVA')
