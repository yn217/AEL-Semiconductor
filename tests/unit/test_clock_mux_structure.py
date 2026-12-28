import sys
import unittest
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sael.analysis.clock_mux_structure import clock_mux_structure
from sael.core.clock_reset_analysis_bridge import analyze_clock_reset_records


class ClockMuxStructureTest(unittest.TestCase):
    def setUp(self):
        self.text = ('// 日本語😀\r\nmodule m(input a,b,sel,output wire outclk); '
                     'assign outclk = sel ? a : b; endmodule')

    def test_direct_mux_has_ordered_branches_and_no_glitch_proof(self):
        result = clock_mux_structure(self.text, module='m', output_signal='outclk')
        self.assertEqual((result['select'], result['inputSignals'], result['glitchFree']),
                         ('sel', ['a', 'b'], 'unknown'))
        span = result['span']
        self.assertEqual(self.text.encode()[span['startByte']:span['endByte']], b'outclk = sel ? a : b')

    def test_multiple_drivers_and_complex_select_are_unknown(self):
        for text in (self.text.replace('endmodule', 'assign outclk = a; endmodule'),
                     self.text.replace('sel ? a : b', '(sel & a) ? a : b'),
                     self.text.replace('assign outclk = sel ? a : b;', 'always_comb outclk = sel ? a : b;')):
            self.assertEqual(clock_mux_structure(text, module='m', output_signal='outclk')['status'], 'unknown')

    def test_bridge_does_not_promote_mux_to_glitch_free(self):
        gate = dict(id='G', kind='clock_mux', snapshot='S', profile='P', mode='func', sourceRef='SPEC',
                    outputRef='top.outclk', switchCondition='sel', glitchFree=True, clockInputs=['a', 'b'])
        source = dict(snapshot='S', profile='P', mode='func', sourceRef='RTL', outputRef='top.outclk',
                      module='m', outputSignal='outclk', text=self.text, contentHash=sha256(self.text.encode()).hexdigest())
        def analyze(s, g=gate):
            return analyze_clock_reset_records([], snapshot='S', profile='P', mode='func',
                                               gating=[g], gating_rtl_sources={'G': s})
        result = analyze(source)
        self.assertEqual(result['gatingStructureEvidence']['G']['inputMatch'], 'match')
        self.assertEqual(result['gating'][0]['status'], 'unknown')
        self.assertEqual(result['gating'][0]['diagnostics'][0]['code'], 'rtl_not_compared')
        mismatch = analyze(source, dict(gate, clockInputs=['b', 'a'], switchCondition='other'))
        self.assertEqual(mismatch['gatingStructureEvidence']['G']['inputMatch'], 'mismatch')
        self.assertIn('switch_condition_mismatch', [d['code'] for d in mismatch['gating'][0]['diagnostics']])
        bad = analyze(dict(source, text=self.text + ' '))
        self.assertEqual(bad['diagnostics'][0]['code'], 'gating_source_hash_mismatch')
        conflict = analyze(source, dict(gate, rtlSelect='sel', rtlGlitchFreeStructure=True))
        self.assertEqual(conflict['gating'][0]['status'], 'unknown')


if __name__ == '__main__':
    unittest.main()
