import sys
import unittest
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sael.analysis.reset_release_structure import reset_release_structure
from sael.core.clock_reset_analysis_bridge import analyze_clock_reset_records


class ResetReleaseStructureTest(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / 'examples/async_fifo/rtl/async_fifo.sv').read_bytes().decode('utf8')

    def extract(self, text):
        return reset_release_structure(text, module='async_fifo', clock_signal='wclk',
                                       reset_signal='arst_n', stage_signal='wrst_sync')

    def test_fifo_reset_structure_and_original_spans(self):
        result = self.extract(self.text)
        self.assertEqual((result['status'], result['rtlStages'], result['polarity']), ('candidate', 2, 'low'))
        raw = self.text.encode('utf8')
        self.assertEqual([raw[s['startByte']:s['endByte']].strip() for s in result['spans']],
                         [b"wrst_sync <= '0", b"wrst_sync <= {wrst_sync[0], 1'b1}"])
        self.assertEqual(result['safety'], 'not_proven')

    def test_wrong_shift_or_extra_driver_remains_unknown(self):
        for text in (self.text.replace("{wrst_sync[0], 1'b1}", "{wrst_sync[0], 1'b0}"),
                     self.text.replace('endmodule', "assign wrst_sync = '0;\nendmodule"),
                     self.text.replace('negedge arst_n', 'posedge arst_n', 1)):
            with self.subTest(text=text[:40]):
                self.assertEqual(self.extract(text)['status'], 'unknown')

    def test_unicode_directive_comment_preserves_byte_offsets(self):
        text = self.text.replace('`timescale 1ns/100ps', '`timescale 1ns/100ps // 日本語😀')
        result = self.extract(text)
        self.assertEqual(result['status'], 'candidate')
        raw = text.encode('utf8')
        self.assertEqual(raw[result['spans'][0]['startByte']:result['spans'][0]['endByte']],
                         b"wrst_sync <= '0")

    def test_bridge_compares_stages_without_inventing_clock_activity(self):
        record = dict(id='R', kind='ResetDomain', snapshotId='S', profileId='P', instancePath=['top'],
                      reviewState='candidate', signalRef='arst_n', polarity='low', assertion='async',
                      deassertion='sync', targetClockRefs=['wclk', 'rclk'], syncStages=3,
                      minWidth='unknown', releaseCondition='unknown', anchors=[dict(anchorId='A')])
        source = dict(snapshot='S', profile='P', mode='func', sourceRef='ART-RTL', text=self.text,
                      contentHash=sha256(self.text.encode()).hexdigest(), resetRef='arst_n', targetClockRef='wclk',
                      module='async_fifo', clockSignal='wclk', resetSignal='arst_n', stageSignal='wrst_sync')
        result = analyze_clock_reset_records([record], snapshot='S', profile='P', mode='func',
                                             reset_rtl_sources={'R': [source]})
        evidence = result['resetStructureEvidence']['R'][0]
        self.assertEqual((evidence['structureMatch'], evidence['mismatchedFields']), ('mismatch', ['syncStages']))
        self.assertEqual(result['resets'][0]['completion'], 'unknown')
        bad = analyze_clock_reset_records([record], snapshot='S', profile='P', mode='func',
                                          reset_rtl_sources={'R': [dict(source, mode='other')]})
        self.assertEqual(bad['diagnostics'][0]['code'], 'reset_source_scope_or_conflict')
        duplicate = analyze_clock_reset_records([record], snapshot='S', profile='P', mode='func',
                                               reset_rtl_sources={'R': [source, source]})
        self.assertEqual(duplicate['resetStructureEvidence'], {})
        self.assertEqual(len(duplicate['diagnostics']), 2)


if __name__ == '__main__':
    unittest.main()
