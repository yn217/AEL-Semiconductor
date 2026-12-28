import sys
import unittest
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sael.analysis.reconvergence_structure import reconvergence_structure
from sael.core.clock_reset_analysis_bridge import analyze_clock_reset_records


class ReconvergenceStructureTest(unittest.TestCase):
    def setUp(self):
        self.text = ('// 日本語😀\r\nmodule m(input clk,src,output wire sink); logic a1,a2,b1,b2; '
                     'always_ff @(posedge clk) begin a1 <= src; a2 <= a1; b1 <= src; b2 <= b1; end '
                     'assign sink = a2 & ~b2; endmodule')
        self.paths = [dict(id='A', sourceSignal='src', destinationSignal='a2'),
                      dict(id='B', sourceSignal='src', destinationSignal='b2')]

    def extract(self, text=None, paths=None):
        return reconvergence_structure(self.text if text is None else text, module='m', clock_signal='clk',
                                       paths=self.paths if paths is None else paths, sink_signal='sink')

    def test_independent_chains_reach_same_sink(self):
        result = self.extract()
        self.assertEqual(result['status'], 'candidate')
        self.assertEqual([p['id'] for p in result['paths']], ['A', 'B'])
        span = result['sinkSpan']
        self.assertEqual(self.text.encode()[span['startByte']:span['endByte']], b'sink = a2 & ~b2')
        self.assertEqual(result['safety'], 'not_proven')

    def test_incomplete_shared_or_unrelated_paths_do_not_prove_absence(self):
        shared = self.text.replace('b1 <= src;', 'b1 <= a1;')
        for text in (self.text.replace('a2 & ~b2', 'a2 & src'), shared,
                     self.text.replace('assign sink =', 'always_comb sink =')):
            self.assertEqual(self.extract(text)['status'], 'unknown')
        self.assertEqual(self.extract(paths=[self.paths[0], self.paths[0]])['status'], 'unknown')
        branched = self.text.replace('b1 <= src;', 'b1 <= a1;')
        self.assertEqual(self.extract(branched, [self.paths[0],
            dict(id='B', sourceSignal='a1', destinationSignal='b2')])['status'], 'unknown')

    def test_bridge_reports_candidate_and_rejects_wrong_scope(self):
        record = dict(id='X', kind='CrossingIntent', snapshotId='S', profileId='P', instancePath=['top'],
            reviewState='candidate', sourceEndpoint='a.src', destinationEndpoint='b.sink', transferKind='level',
            syncMethod='2ff', stages=2, stabilityWindow='unknown', pulseInterval='unknown',
            resetRelation='unknown', clockStopPolicy='unknown')
        source = dict(snapshot='S', profile='P', mode='func', sourceRef='RTL', sourceEndpoint='a.src',
                      destinationEndpoint='b.sink', text=self.text, contentHash=sha256(self.text.encode()).hexdigest(),
                      module='m', clockSignal='clk', paths=self.paths, sinkSignal='sink')
        result = analyze_clock_reset_records([record], snapshot='S', profile='P', mode='func',
                                             reconvergence_rtl_sources={'X': source})
        self.assertEqual(result['crossings'][0]['reconvergence']['reconvergence'], 'detected')
        bad = analyze_clock_reset_records([record], snapshot='S', profile='P', mode='func',
                                           reconvergence_rtl_sources={'X': dict(source, mode='other')})
        self.assertEqual(bad['crossings'][0]['reconvergence']['reconvergence'], 'unknown')


if __name__ == '__main__':
    unittest.main()
