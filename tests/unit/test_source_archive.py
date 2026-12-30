import sys
import os
from concurrent.futures import Future, ThreadPoolExecutor
from threading import Barrier, Event, Lock
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import source_index
from source_archive import SourceArchive


class SourceArchiveTest(unittest.TestCase):
    def test_cancel_during_copy_keeps_destination_unpublished(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / 'rtl.sv'
            path.write_bytes(b'wire x;\n' * 100)
            source = source_index.open_source(path)
            cancel = Event()
            original_check = source.check

            def cancel_on_open(stream):
                original_check(stream)
                cancel.set()

            with patch("source_archive.source_index.cache_dir", return_value=root / "cache"):
                archive = SourceArchive(root)
                with patch.object(source, "check", side_effect=cancel_on_open):
                    with self.assertRaises(source_index.IndexCancelled):
                        archive.pin("ART-RTL", source, cancel_event=cancel)
                self.assertFalse(archive.path("ART-RTL", source.hash).exists())
                self.assertEqual(list(archive.root.glob(".copy-*")), [])
                cancel.clear()
                archive.pin("ART-RTL", source, cancel_event=cancel)
                self.assertEqual(archive.get("ART-RTL", source.hash).hash, source.hash)

    def test_archive_index_cache_evicts_by_weight(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / 'rtl.sv'
            path.write_bytes(b'wire x;\n')
            source = source_index.open_source(path)
            with patch('source_archive.source_index.cache_dir', return_value=root / 'cache'), \
                    patch('source_archive.ARCHIVE_INDEX_BYTES', 200), \
                    patch('source_archive.source_index.indexed_weight', return_value=100):
                archive = SourceArchive(root)
                for artifact in ('ART-A', 'ART-B', 'ART-C'):
                    archive.pin(artifact, source)
                self.assertNotIn(('ART-A', source.hash), archive._cache)
                self.assertEqual(archive._cache_bytes, 200)
                self.assertEqual(archive.get('ART-A', source.hash).hash, source.hash)
                self.assertNotIn(('ART-B', source.hash), archive._cache)
                with patch('source_archive.source_index.indexed_weight', return_value=201):
                    archive.pin('ART-D', source)
                self.assertNotIn(('ART-D', source.hash), archive._cache)

    def test_repeated_pin_skips_reference_sync_and_repairs_corruption(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "rtl.sv"
            path.write_bytes(b"module fifo; endmodule\r\n")
            source = source_index.open_source(path)
            with patch("source_archive.source_index.cache_dir", return_value=root / "cache"):
                archive = SourceArchive(root)
                archive.pin("ART-RTL", source)
                alias = archive.path("ART-RTL", source.lf_hash).with_suffix(".lfref")
                with patch("source_archive.os.fsync", wraps=os.fsync) as sync:
                    archive.pin("ART-RTL", source)
                    sync.assert_not_called()
                    alias.write_bytes(b"invalid")
                    archive.pin("ART-RTL", source)
                    sync.assert_called_once()
                self.assertEqual(alias.read_text("ascii"), source.hash)
                self.assertEqual(archive.get_normalized("ART-RTL", source.lf_hash).hash, source.hash)

    def test_normalized_identity_survives_restart_and_checks_target(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "spec.md"
            path.write_bytes("仕様\r\n次行\r\n".encode())
            source = source_index.open_source(path)
            with patch("source_archive.source_index.cache_dir", return_value=root / "cache"):
                archive = SourceArchive(root)
                archive.pin("ART-SPEC", source)
                restarted = SourceArchive(root)
                restored = restarted.get_normalized("ART-SPEC", source.lf_hash)
                self.assertEqual(restored.hash, source.hash)
                alias = restarted.path("ART-SPEC", source.lf_hash).with_suffix(".lfref")
                alias.write_text("0"*64, encoding="ascii")
                self.assertIsNone(restarted.get_normalized("ART-SPEC", source.lf_hash))

    def test_concurrent_pin_shares_copy_and_failure_can_retry(self):
        for fail in (False, True):
            with self.subTest(fail=fail), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                path = root / "rtl.sv"
                path.write_bytes(b"module fifo; endmodule\n")
                source = source_index.open_source(path)
                with patch("source_archive.source_index.cache_dir", return_value=root / "cache"):
                    archive = SourceArchive(root)
                    entered, release, waiting, lock = Event(), Event(), Event(), Lock()
                    count = 0
                    class ObservedFuture(Future):
                        def result(self, *args, **kwargs):
                            nonlocal count
                            with lock:
                                count += 1
                                if count == 3:
                                    waiting.set()
                            return super().result(*args, **kwargs)
                    original = archive._pin
                    def slow_pin(*args):
                        entered.set()
                        if not release.wait(5):
                            raise TimeoutError
                        if fail:
                            raise OSError("copy failed")
                        return original(*args)
                    with patch("source_archive.Future", ObservedFuture), patch.object(
                            archive, "_pin", side_effect=slow_pin) as copies:
                        with ThreadPoolExecutor(max_workers=4) as pool:
                            jobs = [pool.submit(archive.pin, "ART-RTL", source) for _ in range(4)]
                            try:
                                self.assertTrue(entered.wait(5))
                                self.assertTrue(waiting.wait(5))
                            finally:
                                release.set()
                            for job in jobs:
                                if fail:
                                    with self.assertRaisesRegex(OSError, "copy failed"):
                                        job.result(timeout=5)
                                else:
                                    job.result(timeout=5)
                        self.assertEqual(copies.call_count, 1)
                    archive.pin("ART-RTL", source)
                    self.assertIsNotNone(archive.get("ART-RTL", source.hash))

    def test_concurrent_restore_shares_verification(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "rtl.sv"
            path.write_bytes(b"module old; endmodule\n")
            source = source_index.open_source(path)
            with patch("source_archive.source_index.cache_dir", return_value=root / "cache"):
                SourceArchive(root).pin("ART-RTL", source)
                archive = SourceArchive(root)
                start, entered, release = Barrier(5), Event(), Event()
                load = archive._load
                def slow_load(*args):
                    entered.set()
                    if not release.wait(5):
                        raise TimeoutError
                    return load(*args)
                def restore():
                    start.wait(timeout=5)
                    return archive.get("ART-RTL", source.hash)
                with patch.object(archive, "_load", side_effect=slow_load) as calls:
                    with ThreadPoolExecutor(max_workers=4) as pool:
                        results = [pool.submit(restore) for _ in range(4)]
                        start.wait(timeout=5)
                        self.assertTrue(entered.wait(5))
                        release.set()
                        restored = [future.result(timeout=5) for future in results]
                    self.assertEqual(calls.call_count, 1)
                    self.assertTrue(all(item is restored[0] for item in restored))

    def test_restart_rejects_same_stamp_archive_corruption(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "rtl.sv"
            path.write_bytes(b"module old; endmodule\n")
            source = source_index.open_source(path)
            with patch("source_archive.source_index.cache_dir", return_value=root / "cache"):
                archive = SourceArchive(root)
                archive.pin("ART-RTL", source)
                pinned = archive.path("ART-RTL", source.hash)
                stamp = pinned.stat()
                pinned.write_bytes(b"module bad; endmodule\n")
                os.utime(pinned, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
                self.assertIsNone(SourceArchive(root).get("ART-RTL", source.hash))

    def test_pinned_bytes_survive_source_change_and_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "rtl.sv"
            path.write_bytes(b"module old; endmodule\n")
            source = source_index.open_source(path)
            with patch("source_archive.source_index.cache_dir", return_value=root / "cache"):
                archive = SourceArchive(root)
                archive.pin("ART-RTL", source)
                path.write_bytes(b"module new; endmodule\n")
                reopened = SourceArchive(root)
                with patch.object(source_index.Source, "__init__", side_effect=AssertionError("full scan")):
                    pinned = reopened.get("ART-RTL", source.hash)
                self.assertEqual(pinned.read(1, 2)[0], "module old; endmodule")
                reopened.path("ART-RTL", source.hash).write_bytes(b"corrupt")
                self.assertIsNone(reopened.get("ART-RTL", source.hash))
                with self.assertRaises(ValueError):
                    reopened.get("../outside", source.hash)

    def test_changed_source_is_not_published(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "rtl.sv"
            path.write_bytes(b"old")
            source = source_index.open_source(path)
            path.write_bytes(b"new content")
            with patch("source_archive.source_index.cache_dir", return_value=root / "cache"):
                archive = SourceArchive(root)
                with self.assertRaises(source_index.Changed):
                    archive.pin("ART-RTL", source)
                self.assertIsNone(archive.get("ART-RTL", source.hash))
