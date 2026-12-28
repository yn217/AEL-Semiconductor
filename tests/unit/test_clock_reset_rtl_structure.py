import sys
import unittest
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sael.analysis.clock_reset_rtl_structure import synchronizer_stages
from sael.core.clock_reset_analysis_bridge import analyze_clock_reset_records


class ClockResetRtlStructureTest(unittest.TestCase):
    def test_fifo_chain_uses_original_byte_spans(self):
        text = (ROOT / 'examples/async_fifo/rtl/async_fifo.sv').read_bytes().decode('utf8')
        result = synchronizer_stages(text, module='async_fifo', source_signal='wgray',
                                     destination_signal='rq2_wgray', clock_signal='rclk')
        self.assertEqual((result['status'], result['rtlStages'], result['safety']),
                         ('candidate', 2, 'not_proven'))
        raw = text.encode('utf8')
        self.assertEqual([raw[s['startByte']:s['endByte']].strip() for s in result['spans']],
                         [b'rq1_wgray <= wgray', b'rq2_wgray <= rq1_wgray'])

    def test_conditional_or_multiple_drivers_are_unknown(self):
        template = ('module m(input clk, rst, src, en, output logic q2); logic q1; '
                    'always_ff @(posedge clk or negedge rst) begin if (!rst) begin '
                    "q1 <= '0; q2 <= '0; end else begin q1 <= src; {second} end end "
                    '{other} endmodule')
        for second, other in [('if (en) q2 <= q1;', ''),
                              ('q2 <= q1;', 'always_ff @(posedge clk) q1 <= en;')]:
            with self.subTest(second=second, other=other):
                result = synchronizer_stages(template.format(second=second, other=other), module='m',
                    source_signal='src', destination_signal='q2', clock_signal='clk')
                self.assertEqual(result['status'], 'unknown')

    def test_bridge_requires_matching_source_scope(self):
        base = dict(snapshotId='S', profileId='P', instancePath=['top'], reviewState='candidate')
        crossing = dict(base, id='X', kind='CrossingIntent', sourceEndpoint='a.src', destinationEndpoint='b.q2',
                        transferKind='level', syncMethod='2ff', stages=2, stabilityWindow='unknown',
                        pulseInterval='unknown', resetRelation='unknown', clockStopPolicy='unknown')
        text = ('module m(input clk, src, output logic q2); logic q1; '
                'always_ff @(posedge clk) begin q1 <= src; q2 <= q1; end endmodule')
        source = dict(snapshot='S', profile='P', mode='func', sourceRef='ART-RTL', text=text, module='m',
                      sourceSignal='src', destinationSignal='q2', clockSignal='clk', sourceEndpoint='a.src',
                      destinationEndpoint='b.q2', contentHash=sha256(text.encode()).hexdigest())
        result = analyze_clock_reset_records([crossing], snapshot='S', profile='P', mode='func',
                                             rtl_sources={'X': source})
        self.assertEqual(result['crossings'][0]['synchronizer']['structureMatch'], 'match')
        self.assertEqual(result['rtlStructureEvidence']['X']['rtlStages'], 2)
        bad = analyze_clock_reset_records([crossing], snapshot='S', profile='P', mode='func',
                                         rtl_sources={'X': dict(source, mode='other')})
        self.assertEqual(bad['crossings'][0]['synchronizer']['structureMatch'], 'unknown')
        self.assertEqual(bad['diagnostics'][0]['code'], 'rtl_source_scope_or_conflict')
        bad = analyze_clock_reset_records([crossing], snapshot='S', profile='P', mode='func',
                                         rtl_sources={'X': dict(source, text=text + ' ')})
        self.assertEqual(bad['diagnostics'][0]['code'], 'rtl_source_hash_mismatch')
        self.assertEqual(bad['crossings'][0]['synchronizer']['structureMatch'], 'unknown')


if __name__ == '__main__':
    unittest.main()
