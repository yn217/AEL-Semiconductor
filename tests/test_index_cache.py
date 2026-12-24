"""Cache regression tests and one cross-process 1M-line measurement."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from threading import Event, Thread
from time import perf_counter
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import source_index as idx


def load_large(folder):
    start = perf_counter()
    src = idx.index_files({"rtl": folder / "large.sv"}, folder, cache=folder)["rtl"]
    elapsed = perf_counter() - start
    return dict(seconds=elapsed, digest=src.hash, lines=src.lines,
                last=src.read(999_999, 2), payload=src.offsets.itemsize * len(src.offsets))


class CacheTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.paths = {name: self.root / name for name in ("a.sv", "b.sv")}
        for name, path in self.paths.items():
            path.write_bytes(f"// {name}\r\n".encode() * 300)

    def run_index(self, expected, **options):
        built = []
        initialize = idx.Source.__init__

        def count(source, path, stamp, cancel_event=None):
            built.append(path.name)
            initialize(source, path, stamp, cancel_event)

        with patch.object(idx.Source, "__init__", count):
            sources = idx.index_files(self.paths, self.root, cache=self.root, **options)
        self.assertCountEqual(built, expected)
        self.assertEqual(list(sources), list(self.paths))
        return sources

    def test_recover_corrupt_offset_index_without_touching_sources(self):
        database = self.root / "offsets-v1.sqlite"
        originals = {path: path.read_bytes() for path in self.paths.values()}
        with patch.object(idx, "cache_dir", return_value=self.root):
            self.assertEqual(idx.recover_offset_index(self.root)["status"], "missing")
            database.write_bytes(b"not a sqlite database")
            preview = idx.recover_offset_index(self.root)
            self.assertEqual(preview["status"], "corrupt")
            self.assertTrue(database.exists())
            journal = Path(str(database) + "-wal")
            journal.write_bytes(b"active")
            with self.assertRaisesRegex(ValueError, "journal"):
                idx.recover_offset_index(self.root, apply=True)
            journal.unlink()
            result = idx.recover_offset_index(self.root, apply=True)
            self.assertEqual(Path(result["quarantine"]).read_bytes(), b"not a sqlite database")
            self.assertFalse(database.exists())
            rebuilt = idx.index_files(self.paths, self.root, cache=self.root)
            self.assertEqual(idx.recover_offset_index(self.root, apply=True)["status"], "healthy")
            self.assertTrue(database.exists())
            self.assertEqual(rebuilt["a.sv"].read(1, 1), ["// a.sv"])
        self.assertEqual({path: path.read_bytes() for path in self.paths.values()}, originals)

    def test_incremental(self):
        old = self.run_index(self.paths)
        self.run_index([])
        with self.paths["a.sv"].open("ab") as f:
            f.write(b"endmodule")
        current = self.run_index(["a.sv"])
        self.assertEqual(current["a.sv"].read(301, 1), ["endmodule"])
        self.assertNotEqual(old["a.sv"].hash, current["a.sv"].hash)
        with self.assertRaises(idx.Changed):
            old["a.sv"].read(1, 1)
        self.run_index(self.paths, full=True)

    def test_duplicate_paths_share_one_index_per_batch(self):
        self.paths["alias"] = self.paths["a.sv"]
        first = self.run_index(["a.sv", "b.sv"], full=True)
        self.assertIs(first["a.sv"], first["alias"])
        reopened = self.run_index([])
        self.assertIs(reopened["a.sv"], reopened["alias"])
        verified = self.run_index([], verify=True, previous=first)
        self.assertIs(verified["a.sv"], first["a.sv"])
        self.assertIs(verified["a.sv"], verified["alias"])

    def test_invalid_offset_row(self):
        self.run_index(self.paths)
        for mutation in ("zeroblob(length(data))", "x'00'"):
            with closing(sqlite3.connect(self.root / "offsets-v1.sqlite")) as db, db:
                db.execute(f"UPDATE offsets SET data={mutation} WHERE path=?", (str(self.paths["b.sv"]),))
            repaired = self.run_index(["b.sv"])
            self.assertEqual(repaired["b.sv"].read(300, 1), ["// b.sv"])
            self.run_index([])

    def test_crlf_on_chunk_boundary(self):
        from hashlib import sha256
        path = self.root / "split.sv"
        data = (b"x\n" * 255 + b"z" * (idx.LIMIT-511) + b"\r\n" + b"module\r\n" * 260)
        path.write_bytes(data)
        src = idx.open_source(path)
        self.assertEqual(src.hash, sha256(data).hexdigest())
        self.assertEqual(src.lf_hash, sha256(data.replace(b"\r\n", b"\n")).hexdigest())
        self.assertEqual(src.lines, 517)
        self.assertEqual(src.read(257, 1), ["module"])
        self.assertEqual(src.read(516, 2), ["module",""])

    def test_raw_and_normalized_hashes(self):
        from hashlib import sha256
        path = self.root / "hashes.sv"
        for data in (b"", b"module x;\nendmodule\n", b"a\rb",
                     b"x" * idx.LIMIT + b"\r\ny\r\n",
                     b"x" * (idx.LIMIT - 1) + b"\r\nend\r"):
            path.write_bytes(data)
            if b"\r" in data.replace(b"\r\n", b"\n"):
                with self.assertRaises(idx.UnsupportedNewline) as error:
                    idx.open_source(path)
                self.assertEqual(error.exception.digest, sha256(data).hexdigest())
                continue
            source = idx.open_source(path)
            self.assertEqual(source.hash, sha256(data).hexdigest())
            self.assertEqual(source.lf_hash, sha256(data.replace(b"\r\n", b"\n")).hexdigest())

    def test_sparse_checkpoint_skip_does_not_consume_page_budget(self):
        path = self.root / "long-lines.sv"
        line = b"x" * (128 * 1024) + b"\n"
        path.write_bytes(line * 12)
        src = idx.open_source(path)
        self.assertEqual(src.read(12, 1), [line[:-1].decode("utf8")])

    def test_unicode_byte_offsets_and_end_exclusive_newline(self):
        path = self.root / "coordinates.sv"
        raw = "// α\r\nmodule m;\r\nendmodule\r\n".encode("utf8")
        path.write_bytes(raw)
        source = idx.open_source(path)
        module_start = raw.index(b"module")
        module_end = raw.index(b"\r\n", module_start)
        self.assertEqual(source.byte_offset(2, 1), module_start)
        self.assertEqual(source.byte_offset(2, 7), module_start + len(b"module"))
        self.assertEqual(source.byte_offset(3, 1), raw.index(b"endmodule"))
        self.assertEqual(source.byte_offset(4, 1), len(raw))
        self.assertEqual(source.byte_offset(2, 1) < module_end, True)

    def test_byte_offset_cache_is_bounded_lru(self):
        source = idx.open_source(self.paths["a.sv"])
        with patch.object(idx, "OFFSET_CACHE_LIMIT", 2):
            first = source.byte_offset(1, 1)
            source.byte_offset(2, 1)
            self.assertEqual(source.byte_offset(1, 1), first)  # promote the hot key
            source.byte_offset(3, 1)
        self.assertEqual(list(source._byte_offset_cache), [(1, 1), (3, 1)])
        self.assertEqual(len(source._byte_offset_cache), 2)

    def test_parallel_file_queue_is_bounded(self):
        from concurrent.futures import wait as real_wait
        files = {f"rtl-{i}": self.root / f"rtl-{i}.sv" for i in range(25)}
        for i, path in enumerate(files.values()):
            path.write_bytes((f"module m{i};\nendmodule\n" * 8).encode())
        cache = self.root / "parallel"
        cache.mkdir()
        outstanding = []

        def measured_wait(futures, **kwargs):
            outstanding.append(len(futures))
            return real_wait(futures, **kwargs)

        with patch("concurrent.futures.wait", measured_wait):
            result = idx.index_files(files, self.root, cache=cache, workers=2)
        self.assertEqual(len(result), len(files))
        self.assertTrue(outstanding)
        self.assertLessEqual(max(outstanding), 4)

    def test_cooperative_cancel_keeps_partial_offsets_out_of_sqlite(self):
        path = self.root / "cancel-me.sv"
        path.write_bytes(b"module m;\n" + b"wire x;\n" * 600_000 + b"endmodule\n")
        cache = self.root / "cancel-cache"
        cache.mkdir()
        cancel, entered = Event(), Event()
        errors = []
        original = idx.Source.__init__

        def wait_then_index(source, source_path, stamp, cancel_event=None):
            entered.set()
            if not cancel_event.wait(timeout=2):
                raise TimeoutError("test did not request indexing cancellation")
            original(source, source_path, stamp, cancel_event)

        def run_index():
            try:
                idx.index_files({"cancel": path}, self.root, cache=cache,
                                workers=1, cancel_event=cancel)
            except Exception as exc:
                errors.append(exc)

        with patch.object(idx.Source, "__init__", wait_then_index):
            worker = Thread(target=run_index)
            worker.start()
            self.assertTrue(entered.wait(timeout=2))
            cancel.set()
            worker.join(timeout=3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(len(errors), 1)
        self.assertIsInstance(errors[0], idx.IndexCancelled)
        with closing(sqlite3.connect(cache / "offsets-v1.sqlite")) as db:
            rows = db.execute("SELECT path FROM offsets").fetchall()
        self.assertEqual(rows, [])

    def test_process_restart(self):
        file = self.root / "large.sv"
        block = b"  wire flag = enable; // cache benchmark\r\n" * 1000
        with file.open("wb") as f:
            for _ in range(999):
                f.write(block)
            f.write(b"// generated\r\n" * 998 + b"// penultimate\r\nendmodule")
        initial = load_large(self.root)
        result = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--reopen", str(self.root)],
                                check=True, capture_output=True, text=True, timeout=60)
        restart = json.loads(result.stdout)
        first, second = initial.pop("seconds"), restart.pop("seconds")
        self.assertEqual(initial, restart)
        self.assertEqual(initial["lines"], 1_000_000)
        self.assertEqual(initial["last"], ["// penultimate", "endmodule"])
        print(f"{file.stat().st_size:,} bytes, offsets {initial['payload']:,} bytes, "
              f"first index {first:.4f}s, fresh process cache load {1000*second:.2f}ms "
              "(excluding interpreter startup)")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--reopen"]:
        with patch.object(idx.Source, "__init__", side_effect=AssertionError("unexpected rescan")):
            print(json.dumps(load_large(Path(sys.argv[2]))))
    else:
        unittest.main()
