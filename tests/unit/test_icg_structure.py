import sys
import unittest
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sael.analysis.icg_structure import icg_connections
from sael.core.clock_reset_analysis_bridge import analyze_clock_reset_records


class IcgStructureTest(unittest.TestCase):
    def setUp(self):
        self.text = ('// 日本語😀\r\nmodule m(input clk,en,te,output gclk); '
                     'ICG u_icg(.CLK(clk), .EN(en), .TE(te), .GCLK(gclk)); endmodule')
        self.ports = dict(clock='CLK', enable='EN', testEnable='TE', output='GCLK')

    def extract(self, text, **changes):
        args = dict(module='m', instance='u_icg', cell_type='ICG', ports=self.ports, output_signal='gclk')
        return icg_connections(text, **dict(args, **changes))

    def test_connections_have_original_byte_spans(self):
        result = self.extract(self.text)
        self.assertEqual(result['signals'], dict(clock='clk', enable='en', testEnable='te', output='gclk'))
        raw = self.text.encode()
        self.assertEqual(raw[result['spans']['testEnable']['startByte']:result['spans']['testEnable']['endByte']],
                         b'.TE(te)')
        self.assertEqual((result['cellSemantics'], result['safety']), ('caller_supplied', 'not_proven'))

    def test_unmapped_or_ambiguous_connections_are_unknown(self):
        for text in (self.text.replace('.TE(te), ', ''), self.text.replace('ICG u_icg', 'OTHER u_icg'),
                     self.text.replace('.EN(en)', '.EN(en & te)'),
                     self.text.replace('endmodule', 'assign gclk = clk; endmodule')):
            self.assertEqual(self.extract(text)['status'], 'unknown')
        self.assertEqual(self.extract(self.text, ports=dict(self.ports, testEnable='EN'))['status'], 'unknown')

    def test_bridge_checks_enable_test_and_clock_without_proving_cell(self):
        gate = dict(id='G', kind='icg', snapshot='S', profile='P', mode='func', sourceRef='SPEC',
                    outputRef='top.gclk', clockInput='clk', enableSpec='en', testEnableSpec='other')
        source = dict(snapshot='S', profile='P', mode='func', sourceRef='RTL', outputRef='top.gclk',
                      module='m', instance='u_icg', cellType='ICG', ports=self.ports, outputSignal='gclk',
                      text=self.text, contentHash=sha256(self.text.encode()).hexdigest())
        result = analyze_clock_reset_records([], snapshot='S', profile='P', mode='func', gating=[gate],
                                             gating_rtl_sources={'G': source})
        codes = [d['code'] for d in result['gating'][0]['diagnostics']]
        self.assertIn('testEnableSpec_mismatch', codes)
        self.assertIn('cell_semantics_unverified', codes)
        self.assertEqual(result['gating'][0]['status'], 'unknown')
        result = analyze_clock_reset_records([], snapshot='S', profile='P', mode='func',
                    gating=[dict(gate, testEnableSpec='te', clockInput='other')], gating_rtl_sources={'G': source})
        self.assertIn('clock_input_mismatch', [d['code'] for d in result['gating'][0]['diagnostics']])


if __name__ == '__main__':
    unittest.main()
