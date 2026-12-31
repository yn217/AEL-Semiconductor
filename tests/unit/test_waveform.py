from pathlib import Path
from contextlib import closing
import sys
import hashlib
import json
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event, Thread
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from urllib.parse import urlencode
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import waveform
from source_index import open_source
import serve
from project_init import record, encode

VCD = """$timescale 1 ns $end
$scope module top $end
$var wire 1 ! clk $end
$var wire 4 " data $end
$var wire 4 " alias $end
$upscope $end
$enddefinitions $end
$dumpvars
0!
bx "
$end
#5
1!
b1010 "
#10
0!
"""


class WaveformTests(unittest.TestCase):
    def test_alias_windows_share_scan_but_keep_lane_budgets(self):
        with TemporaryDirectory() as tmp:
            path, db = Path(tmp) / 'run.vcd', Path(tmp) / 'wave.sqlite'
            path.write_text(VCD, encoding='ascii')
            waveform.build(open_source(path), db)
            connect, statements = sqlite3.connect, []
            def traced(*args, **kwargs):
                conn = connect(*args, **kwargs)
                conn.set_trace_callback(statements.append)
                return conn
            with patch.object(waveform.sqlite3, 'connect', side_effect=traced):
                result = waveform.query(db, signals=[2, 3], start=0, end=10)
            self.assertEqual(result['signals'][0]['changes'], result['signals'][1]['changes'])
            scans = [s for s in statements if 'SELECT t,value,epoch,1,rowid FROM changes' in s]
            self.assertEqual(len(scans), 1)
            with patch.object(waveform, 'MAX_EVENTS', 2):
                limited = waveform.query(db, signals=[2, 3], start=0, end=10)
            self.assertTrue(limited['truncated'])
            self.assertTrue(all(len(lane['changes']) <= 1 for lane in limited['signals']))

    def test_declared_ranges_preserve_distinct_signal_names_and_aliases(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path, db = root / 'run.vcd', root / 'wave.sqlite'
            path.write_text("""$scope module top $end
$var wire 4 ! bus [7:4] $end
$var wire 4 ! alias [0:3] $end
$var wire 1 @ bit [0] $end
$var wire 1 # bit [1] $end
$upscope $end
$enddefinitions $end
b1010 !
0@
1#
""", encoding='ascii')
            waveform.build(open_source(path), db)
            names = [s['name'] for s in waveform.query(db)['signals']]
            self.assertEqual(names, ['top.bus[7:4]', 'top.alias[0:3]', 'top.bit[0]', 'top.bit[1]'])
            lanes = waveform.query(db, signals=[1, 2, 3, 4])['signals']
            self.assertEqual(lanes[0]['changes'], lanes[1]['changes'])
            self.assertNotEqual(lanes[2]['changes'], lanes[3]['changes'])

    def test_signal_search_index_preserves_literal_matching_and_pagination(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path, db = root / 'run.vcd', root / 'wave.sqlite'
            header = ['$scope module Top $end']
            header.extend(f'$var wire 1 c{i} bus_{i:03d}$data $end' for i in range(240))
            path.write_text('\n'.join([*header, '$upscope $end', '$enddefinitions $end', '']), encoding='ascii')
            waveform.build(open_source(path), db)
            terms = ['bus_', 'BUS_', 'Top.bus_1', '$data', 'bus_09', '_', '%', 'missing']
            indexed = [waveform.query(db, search=term) for term in terms]
            page = waveform.query(db, search='bus_', after=indexed[0]['nextAfter'])
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.execute("UPDATE meta SET value='like' WHERE key='signalSearchIndex'")
            for term, result in zip(terms, indexed):
                fallback = waveform.query(db, search=term)
                self.assertEqual(result['signals'], fallback['signals'], term)
                self.assertEqual(result['nextAfter'], fallback['nextAfter'], term)
            fallback_page = waveform.query(db, search='bus_', after=indexed[0]['nextAfter'])
            self.assertEqual(page['signals'], fallback_page['signals'])

    def test_dense_first_lane_does_not_starve_later_signals(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / 'run.vcd'
            path.write_text(VCD, encoding='ascii')
            db = root / 'wave.sqlite'
            waveform.build(open_source(path), db)
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.executemany('INSERT INTO changes VALUES(?,?,?,?)',
                                 (('!', t, str(t % 2), 0) for t in range(11, 100)))
            with patch.object(waveform, 'MAX_EVENTS', 4):
                result = waveform.query(db, signals=[1, 2], start=0, end=100)
            clock, data = result['signals']
            self.assertTrue(result['truncated'])
            self.assertEqual(len(clock['changes']), 2)
            self.assertEqual(clock['validBefore'], 10)
            self.assertEqual(data['changes'], [(0, 'x'), (5, '1010')])
            self.assertIsNone(data['validBefore'])
            with patch.object(waveform, 'MAX_WINDOW_BYTES', 6):
                result = waveform.query(db, signals=[1, 2], start=0, end=100)
            self.assertTrue(result['signals'][1]['changes'])
            self.assertLessEqual(sum(len(value or '') for lane in result['signals']
                                     for _, value in lane['changes']), 6)

    def test_large_window_reads_only_the_bounded_prefix(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / 'run.vcd'
            path.write_text(VCD, encoding='ascii')
            db = root / 'wave.sqlite'
            waveform.build(open_source(path), db)
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.executemany('INSERT INTO changes VALUES(?,?,?,?)',
                                 (('!', t, str(t % 2), 0) for t in range(11, 100011)))
            connect = sqlite3.connect
            steps = []
            def bounded_connect(*args, **kwargs):
                conn = connect(*args, **kwargs)
                def progress():
                    steps.append(1)
                    return len(steps) > 100
                conn.set_progress_handler(progress, 100)
                return conn
            with patch.object(waveform.sqlite3, 'connect', side_effect=bounded_connect), patch.object(waveform, 'MAX_EVENTS', 4):
                result = waveform.query(db, signals=[1], start=0, end=100010)
            self.assertTrue(result['truncated'])
            self.assertEqual(result['signals'][0]['validBefore'], 12)
            self.assertLess(len(steps), 100)

    def test_registered_waveform_http(self):
        with TemporaryDirectory() as tmp:
            project = Path(tmp) / "project"
            shutil.copytree(ROOT / "examples/sync_fifo", project)
            path = project / "verif/run.vcd"
            path.write_text(VCD, encoding="ascii")
            artifact = record("Artifact", "ART-WAVE", artifactKind="log", path="verif/run.vcd",
                profiles=["default"], contentHash=hashlib.sha256(path.read_bytes()).hexdigest())
            (project / ".sael/ART-WAVE.json").write_bytes(encode(artifact))
            state = serve.State(SimpleNamespace(project=project, task_cache=Path(tmp) / "jobs.sqlite"))
            model = state.refresh()
            class Handler(serve.Handler):
                def log_message(self, *_args):
                    pass
            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            server.state, server.project = state, project
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{server.server_port}/api/v1/waveform/{model.snapshot_id}/ART-WAVE"
                def get(query=""):
                    req = Request(base + query, headers={"X-SAEL-Session": state.token})
                    with urlopen(req, timeout=5) as response:
                        return json.load(response)
                deadline = time.monotonic() + 10
                while True:
                    result = get()
                    if result["state"] == "ready":
                        break
                    self.assertEqual(result["state"], "running")
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(.05)
                self.assertEqual(len(result["signals"]), 3)
                self.assertEqual([s["id"] for s in get("?after=1")["signals"]], [2, 3])
                with self.assertRaises(HTTPError) as invalid:
                    get("?after=1&offset=1")
                self.assertEqual(invalid.exception.code, 400)
                window = get("?" + urlencode(dict(signals="1,2", start=4, end=10)))
                self.assertEqual(window["signals"][0]["changes"], [["5", "1"], ["10", "0"]])
                self.assertEqual(get("?" + urlencode(dict(signals="1,2", seekTick=5, direction="next")))["tick"], "10")
                self.assertEqual(get("?" + urlencode(dict(signals="1,2", seekTick=5, direction="previous")))["tick"], "0")
                half = get("?" + urlencode(dict(signals="1", start=4, end=10, halfOpen=1)))
                self.assertEqual(half["signals"][0]["changes"], [["5", "1"]])
                with self.assertRaises(HTTPError) as bad_flag:
                    get("?" + urlencode(dict(signals="1", start=4, end=10, halfOpen=2)))
                self.assertEqual(bad_flag.exception.code, 400)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)

    def test_index_and_window(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "run.vcd"
            path.write_text(VCD, encoding="ascii")
            source = open_source(path)
            db = root / "wave.sqlite"
            waveform.build(source, db)
            result = waveform.query(db, search="top.data")
            self.assertEqual(result["meta"]["scale"], "1ns")
            self.assertEqual(result["signals"][0]["id"], 2)
            window = waveform.query(db, signals=[1, 2, 3], start=4, end=10)
            self.assertEqual(window["signals"][0]["initial"], "0")
            self.assertEqual(window["signals"][0]["changes"], [(5, "1"), (10, "0")])
            self.assertEqual(window["signals"][1]["changes"], window["signals"][2]["changes"])
            self.assertFalse(window["truncated"])
            self.assertEqual(waveform.query(db, search="%")["signals"], [])

    def test_indexed_seek_across_dense_lanes_and_gaps(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / 'run.vcd'
            path.write_text(VCD + "#12\n$dumpoff\nx!\n$end\n#20\n$dumpon\n1!\n$end\n#25\n", encoding='ascii')
            db = root / 'wave.sqlite'
            waveform.build(open_source(path), db)
            self.assertEqual(waveform.adjacent(db, [2, 3], 0, 1), 5)
            self.assertEqual(waveform.adjacent(db, [2], 10, 1), 12)
            self.assertEqual(waveform.adjacent(db, [2], 20, -1), 12)
            self.assertEqual(waveform.adjacent(db, [1], -1, 1), 0)
            self.assertEqual(waveform.adjacent(db, [1], waveform.MAX_TIME + 1, -1), 20)
            self.assertIsNone(waveform.adjacent(db, [1], 0, -1))
            with self.assertRaises(ValueError):
                waveform.adjacent(db, [999], 0, 1)
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.executemany('INSERT INTO changes VALUES(?,?,?,?)',
                                 (('!', t, str(t % 2), 0) for t in range(100, 100100)))
            connect = sqlite3.connect
            def bounded_connect(*args, **kwargs):
                conn = connect(*args, **kwargs)
                count = [0]
                def progress():
                    count[0] += 1
                    return count[0] > 100
                conn.set_progress_handler(progress, 100)
                return conn
            with patch.object(waveform.sqlite3, 'connect', side_effect=bounded_connect):
                self.assertEqual(waveform.adjacent(db, [1], 99999, 1), 100000)
                self.assertEqual(waveform.adjacent(db, [1], 99999, -1), 99998)

    def test_signal_keyset_pages_sparse_ids_without_offset_scan(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "run.vcd"
            path.write_text(VCD, encoding="ascii")
            db = root / "wave.sqlite"
            waveform.build(open_source(path), db)
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.executemany("INSERT INTO signals VALUES(?,?,?,?,?)",
                    ((i, str(i), f"top.bus{i}", 1, "wire") for i in range(1000, 21000, 2)))
                if dict(conn.execute('SELECT key,value FROM meta')).get('signalSearchIndex') == 'trigram':
                    conn.execute("INSERT INTO signal_search(signal_search) VALUES('rebuild')")
            first = waveform.query(db, search="top.bus", after=0)
            self.assertEqual(first["nextAfter"], 1198)
            second = waveform.query(db, search="top.bus", after=first["nextAfter"])
            self.assertEqual(second["signals"][0]["id"], 1200)
            connect = sqlite3.connect
            def bounded_connect(*args, **kwargs):
                conn = connect(*args, **kwargs)
                count = [0]
                def progress():
                    count[0] += 1
                    return count[0] > 100
                conn.set_progress_handler(progress, 100)
                return conn
            with patch.object(waveform.sqlite3, "connect", side_effect=bounded_connect):
                page = waveform.query(db, search="top.bus", after=20000)
                self.assertEqual(page["signals"][0]["id"], 20002)
                page = waveform.query(db, search="top.bus", after=0)
                self.assertEqual(page["nextAfter"], 1198)
            with self.assertRaises(ValueError):
                waveform.query(db, after=100, offset=1)

    def test_cancel_does_not_publish(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "run.vcd"
            path.write_text(VCD, encoding="ascii")
            cancel = Event()
            cancel.set()
            with self.assertRaises(waveform.Canceled):
                waveform.build(open_source(path), root / "wave.sqlite", cancel)
            self.assertFalse((root / "wave.sqlite").exists())

    def test_dump_gap_and_partial_resume(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "run.vcd"
            path.write_text(VCD + "#12\n$dumpoff\nx!\nbx \"\n$end\n#20\n$dumpon\n1!\n$end\n#25\n", encoding="ascii")
            db = root / "wave.sqlite"
            waveform.build(open_source(path), db)
            clock = waveform.query(db, signals=[1], start=10, end=25)["signals"][0]
            self.assertEqual(clock["changes"], [(10, "0"), (12, None), (20, None), (20, "1")])
            data = waveform.query(db, signals=[2], start=21, end=25)["signals"][0]
            self.assertIsNone(data["initial"])
            gap = waveform.query(db, signals=[1], start=15, end=19)["signals"][0]
            self.assertIsNone(gap["initial"])
            self.assertEqual(gap["changes"], [])

    def test_truncated_window_marks_first_unavailable_tick(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "run.vcd"
            path.write_text(VCD.replace("#10", "#5\n0!\n#10"), encoding="ascii")
            db = root / "wave.sqlite"
            waveform.build(open_source(path), db)
            with patch.object(waveform, "MAX_EVENTS", 2):
                result = waveform.query(db, signals=[1], start=0, end=10)
            self.assertTrue(result["truncated"])
            self.assertEqual(result["signals"][0]["validBefore"], 5)
            self.assertEqual(result["signals"][0]["changes"], [(0, "0"), (5, "1")])


if __name__ == "__main__":
    unittest.main()
