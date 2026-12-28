import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import wave_model
import waveform
import waveform_analysis
from source_index import open_source


class WaveScopeGuards(unittest.TestCase):
    def test_ambiguous_binding_and_expected_unknown(self):
        bindings = [dict(waveSignalId="s", rtlSignalRef=r, quality="exact") for r in ("a", "b")]
        self.assertIsNone(wave_model.rtl_for_signal(bindings, "s"))
        artifact = dict(format="vcd", coveredRanges=[dict(start=0, end=10)])
        events = [dict(signalId="s", tick=1, value=dict(kind="logic", bits="1"))]
        self.assertEqual(wave_model.compare_expected({"s": dict(tick=1, bits="x")}, artifact, events)["s"]["state"], "unknown")

    def test_real_vcd_and_invalid_real(self):
        header = "$timescale 1 ns $end\n$scope module top $end\n$var real 64 ! analog $end\n$upscope $end\n$enddefinitions $end\n"
        with TemporaryDirectory() as tmp:
            source, db = Path(tmp) / "a.vcd", Path(tmp) / "a.sqlite"
            source.write_text(header + "#0\nr1.25e-3 !\n#2\nr-2.5 !\n", encoding="ascii")
            waveform.build(open_source(source), db)
            lane = waveform.query(db, signals=[1], start=1, end=2)["signals"][0]
            self.assertEqual((lane["initial"], lane["changes"]), ("r:1.25e-3", [(2, "r:-2.5")]))
            source.write_text(header + "#0\nrNaN !\n", encoding="ascii")
            with self.assertRaises(ValueError):
                waveform.build(open_source(source), db)

    def test_ambiguous_order_and_adjacent_ranges(self):
        events = [dict(signalId="s", tick=2, value="0"), dict(signalId="s", tick=2, value="1")]
        ranges = [(0, 5), (5, 10)]
        self.assertEqual(waveform_analysis.evaluate(events, "s", 4, mode="post", covered_ranges=ranges)["reason"], "ambiguous-order")
        self.assertEqual(waveform_analysis.evaluate(events[:1], "s", 7, mode="post", covered_ranges=ranges)["reason"],
                         "unverified-carry")
        same_range = [dict(signalId="s", tick=6, value="0")]
        self.assertEqual(waveform_analysis.evaluate(same_range, "s", 7, mode="post", covered_ranges=ranges)["value"], "0")
        links = [dict(from_=1)]
        version = {k: None for k in waveform_analysis.VERSION_KEYS}
        links = [{"from": 1, "to": t, "evidence": "e", "fromArtifact": "a", "toArtifact": "b", "version": version}
                 for t in (2, 3)]
        source, target = dict(artifactRef="a"), dict(artifactRef="b")
        self.assertEqual(waveform_analysis.correspond(1, "1ns", "1ps", causal_links=links,
                                                      source=source, target=target)["reason"],
                         "conflicting-causal-links")
