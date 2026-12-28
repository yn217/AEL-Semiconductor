from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import waveform
import waveform_analysis
from source_index import open_source


class LargeTickTests(unittest.TestCase):
    def test_unrecognized_timescale_is_retained_without_assuming_units(self):
        text = """$timescale 1 mystery $end
$scope module top $end
$var wire 1 ! clk $end
$upscope $end
$enddefinitions $end
0!
"""
        with TemporaryDirectory() as directory:
            source = Path(directory) / "run.vcd"
            index = Path(directory) / "wave.sqlite"
            source.write_text(text, encoding="ascii")
            waveform.build(open_source(source), index)
            meta = waveform.query(index)["meta"]
            self.assertEqual(meta["scale"], "unknown")
            self.assertEqual(meta["scaleRaw"], "1 mystery")

    def test_exact_indexed_windows_and_seek_across_integer_boundary(self):
        boundary = 2**63
        far = 10**50
        text = f"""$timescale 1ps $end
$scope module top $end
$var wire 1 ! clk $end
$var wire 1 " data $end
$var wire 1 " alias $end
$upscope $end
$enddefinitions $end
$dumpvars
0!
x"
$end
#{boundary}
1!
z"
#{boundary + 1}
$dumpoff
$end
#{far}
$dumpon
$end
#{far + 1}
x"
#{far + 2}
1"
"""
        with TemporaryDirectory() as directory:
            source = Path(directory) / "run.vcd"
            index = Path(directory) / "wave.sqlite"
            source.write_text(text, encoding="ascii")
            waveform.build(open_source(source), index)
            result = waveform.query(index, signals=[2, 3], start=boundary, end=far + 2)
            self.assertEqual(result["recordEnd"], far + 2)
            for lane in result["signals"]:
                self.assertEqual(lane["initial"], "x")
                self.assertEqual(lane["changes"], [(boundary, "z"), (boundary + 1, None),
                                                 (far, None), (far + 1, "x"), (far + 2, "1")])
            gap = waveform.query(index, signals=[2], start=boundary + 2, end=far)
            self.assertIsNone(gap["signals"][0]["initial"])
            self.assertEqual(waveform.adjacent(index, [2], boundary, 1), boundary + 1)
            self.assertEqual(waveform.adjacent(index, [2], far + 1, -1), far)
            self.assertEqual(waveform.adjacent(index, [2], waveform.MAX_TIME + 1, -1), far + 2)
            self.assertIsNone(waveform.adjacent(index, [2], waveform.MAX_TIME + 1, 1))

    def test_missing_value_and_invalid_query_tick_are_rejected(self):
        with self.assertRaises(ValueError):
            waveform_analysis.evaluate([{"signalId": "d", "tick": 0, "value": None}],
                                       "d", 0, mode="post", covered_ranges=[(0, 2)])
        for tick in (-1, True, 0.5):
            with self.subTest(tick=tick), self.assertRaises(ValueError):
                waveform_analysis.evaluate([], "d", tick, mode="post", covered_ranges=[(0, 2)])


if __name__ == "__main__":
    unittest.main()
