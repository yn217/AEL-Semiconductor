"""61章 9.2 索引と取得: VCD索引・区間取得の契約試験 (waveform.py の既存実装を検証)。"""
from pathlib import Path
from contextlib import closing
import sqlite3
import sys
import unittest
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import waveform
from source_index import open_source

HEADER = """$timescale 10 ps $end
$scope module top $end
$var wire 1 ! clk $end
$scope module sub $end
$var wire 4 " data $end
$upscope $end
$var wire 4 " alias $end
$upscope $end
$enddefinitions $end
"""
BODY = "$dumpvars\n0!\nbx \"\n$end\n#5\n1!\nb1010 \"\n#10\n0!\n"


def build(tmp, text, cancel=None):
    path = Path(tmp) / "run.vcd"
    path.write_bytes(text.encode("ascii"))
    db = Path(tmp) / "wave.sqlite"
    waveform.build(open_source(path), db, cancel)
    return db


class IndexTests(unittest.TestCase):
    def test_header_hierarchy_alias_and_timescale(self):
        with TemporaryDirectory() as tmp:
            db = build(tmp, HEADER + BODY)
            result = waveform.query(db)
            self.assertEqual(result["meta"]["scale"], "10ps")
            self.assertEqual([s["name"] for s in result["signals"]],
                             ["top.clk", "top.sub.data", "top.alias"])
            with closing(sqlite3.connect(db)) as conn:
                codes = [r[0] for r in conn.execute("SELECT code FROM signals ORDER BY id")]
            self.assertEqual(codes[1], codes[2])

    def test_missing_timescale_is_unknown_not_assumed(self):
        with TemporaryDirectory() as tmp:
            db = build(tmp, HEADER.split("\n", 1)[1] + BODY)
            self.assertEqual(waveform.query(db)["meta"]["scale"], "unknown")

    def test_window_returns_prior_value_and_in_range_changes(self):
        with TemporaryDirectory() as tmp:
            db = build(tmp, HEADER + BODY)
            w = waveform.query(db, signals=[1], start=6, end=10)["signals"][0]
            self.assertEqual(w["initial"], "1")
            self.assertEqual(w["changes"], [(10, "0")])
            at_change = waveform.query(db, signals=[1], start=5, end=5)["signals"][0]
            self.assertEqual(at_change["initial"], "0")
            self.assertEqual(at_change["changes"], [(5, "1")])

    def test_unobserved_differs_from_no_event(self):
        with TemporaryDirectory() as tmp:
            db = build(tmp, HEADER + BODY)
            quiet = waveform.query(db, signals=[1], start=6, end=9)["signals"][0]
            self.assertEqual((quiet["initial"], quiet["changes"]), ("1", []))
            before = waveform.query(db, signals=[1], start=0, end=0)["signals"][0]
            self.assertIsNone(before["initial"])
            self.assertEqual(before["changes"], [(0, "0")])

    def test_never_initialized_signal_is_unknown(self):
        with TemporaryDirectory() as tmp:
            db = build(tmp, HEADER + "#5\n1!\n#10\n")
            w = waveform.query(db, signals=[2], start=0, end=10)["signals"][0]
            self.assertIsNone(w["initial"])
            self.assertEqual(w["changes"], [])

    def test_dump_off_is_gap_and_marker_is_reported(self):
        with TemporaryDirectory() as tmp:
            db = build(tmp, HEADER + BODY + "#12\n$dumpoff\nx!\n$end\n#20\n$dumpon\n$end\n#25\n")
            w = waveform.query(db, signals=[1], start=13, end=19)["signals"][0]
            self.assertIsNone(w["initial"])
            self.assertEqual(w["changes"], [])
            edge = waveform.query(db, signals=[1], start=10, end=25)["signals"][0]
            self.assertEqual(edge["changes"], [(10, "0"), (12, None), (20, None)])


class LimitTests(unittest.TestCase):
    def test_fsdb_is_not_parsed_directly(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "run.fsdb"
            path.write_bytes(b"FSDB\x00\x01binary")
            with self.assertRaises(Exception):
                waveform.build(open_source(path), Path(tmp) / "wave.sqlite")
            self.assertFalse((Path(tmp) / "wave.sqlite").exists())

    def test_malformed_input_is_rejected_without_publishing(self):
        cases = {
            "unordered time": HEADER + "#10\n1!\n#5\n",
            "unknown id": HEADER + "#1\n1?\n",
            "no enddefinitions": "$timescale 1 ns $end\n",
            "bad scope": "$scope module $end\n",
            "bad vector": HEADER + "#1\nb12 \"\n",
            "time overflow": HEADER + "#9223372036854775808\n",
        }
        for label, text in cases.items():
            with self.subTest(label), TemporaryDirectory() as tmp:
                with self.assertRaises(ValueError):
                    build(tmp, text)
                self.assertFalse((Path(tmp) / "wave.sqlite").exists())

    def test_input_limits(self):
        with patch.object(waveform, "MAX_SIGNALS", 2), TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                build(tmp, HEADER + BODY)
        with patch.object(waveform, "MAX_TOKEN_LINE", 16), TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                build(tmp, HEADER + BODY)

    def test_cancel_and_window_argument_bounds(self):
        with TemporaryDirectory() as tmp:
            cancel = Event()
            cancel.set()
            with self.assertRaises(waveform.Canceled):
                build(tmp, HEADER + BODY, cancel)
            self.assertFalse((Path(tmp) / "wave.sqlite").exists())
            db = build(tmp, HEADER + BODY)
            for kwargs in (dict(signals=[1], start=5, end=4), dict(signals=[1], start=-1, end=3),
                           dict(signals=[1, 1]), dict(signals=list(range(1, 34)))):
                with self.assertRaises(ValueError):
                    waveform.query(db, **kwargs)
            with self.assertRaises(ValueError):
                waveform.query(db, signals=[99], start=0, end=1)


if __name__ == "__main__":
    unittest.main()
