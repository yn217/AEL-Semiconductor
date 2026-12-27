import sqlite3
from contextlib import closing
import hashlib
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import source_index
import model_loader
import serve
from source_archive import SourceArchive


class SourceNewlineTests(unittest.TestCase):
    def test_crlf_across_read_boundary_preserves_coordinates_and_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.sv"
            path.write_bytes(b"x" * (source_index.LIMIT - 1) + b"\r\ny\r\n")
            source = source_index.Source(path, source_index.version(path.stat()))
            self.assertEqual(source.lines, 3)
            self.assertEqual(source.byte_offset(2, 1), source_index.LIMIT + 1)
            self.assertEqual(source.lf_hash, hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest())

    def test_standalone_cr_rejected_including_at_end(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.sv"
            for raw in (b"a\rb\n", b"a\r", b"x" * (source_index.LIMIT - 1) + b"\rx"):
                with self.subTest(size=len(raw)):
                    path.write_bytes(raw)
                    with self.assertRaisesRegex(ValueError, "standalone CR"):
                        source_index.Source(path, source_index.version(path.stat()))

    def test_utf8_validation_spans_chunks_and_rejects_truncated_sequences(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.sv"
            prefix = b"x" * (source_index.LIMIT - 1)
            path.write_bytes(prefix + "信号\n".encode())
            valid = source_index.Source(path, source_index.version(path.stat()))
            self.assertEqual(valid.hash, hashlib.sha256(path.read_bytes()).hexdigest())
            for suffix in (b"\xe4", b"\xe4x\n", b"\xff\n"):
                with self.subTest(suffix=suffix):
                    raw = prefix + suffix
                    path.write_bytes(raw)
                    with self.assertRaises(source_index.UnsupportedEncoding) as error:
                        source_index.Source(path, source_index.version(path.stat()))
                    self.assertEqual(error.exception.digest, hashlib.sha256(raw).hexdigest())

    def test_invalid_encoding_is_isolated_in_project(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            good, bad = root / "good.sv", root / "bad.sv"
            good.write_bytes(b"module good; endmodule\n")
            bad.write_bytes(b"// invalid \xff\n")
            cache = root / "cache"
            cache.mkdir()
            errors = {}
            sources = source_index.index_files({"good": good, "bad": bad}, root,
                                               cache=cache, source_errors=errors)
            self.assertEqual(set(sources), {"good"})
            self.assertIn("UTF-8", errors["bad"]["message"])

    def test_rejection_cache_reuses_only_matching_verified_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "bad.sv"
            path.write_bytes(b"bad\rsource")
            cache = root / "cache"
            cache.mkdir()
            def index(**options):
                errors = {}
                sources = source_index.index_files({"rtl": path}, root, cache=cache,
                                                   source_errors=errors, **options)
                return sources, errors
            _, initial = index()
            with patch.object(source_index, "Source", wraps=source_index.Source) as scan:
                self.assertEqual(index()[1], initial)
                scan.assert_not_called()
                index(verify=True)
                self.assertEqual(scan.call_count, 1)
            with closing(sqlite3.connect(cache / "offsets-v1.sqlite")) as db:
                db.execute("UPDATE rejected_sources SET checksum='corrupt'")
                db.commit()
            with patch.object(source_index, "Source", wraps=source_index.Source) as scan:
                self.assertEqual(index()[1], initial)
                self.assertEqual(scan.call_count, 1)
            path.write_bytes(b"fixed\n")
            sources, errors = index()
            self.assertIn("rtl", sources)
            self.assertFalse(errors)
            with closing(sqlite3.connect(cache / "offsets-v1.sqlite")) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM rejected_sources").fetchone()[0], 0)

    def test_legacy_archive_with_invalid_encoding_is_not_restored(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(source_index, "cache_dir", return_value=root):
                archive = SourceArchive(root)
            raw = b"// invalid \xff\n"
            digest = hashlib.sha256(raw).hexdigest()
            archive.root.mkdir()
            archive.path("ART-RTL", digest).write_bytes(raw)
            self.assertIsNone(archive.get("ART-RTL", digest))

    def test_persisted_index_reused_for_supported_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "source.sv"
            path.write_bytes(b"a\r\nb\n")
            cache = root / "cache"
            cache.mkdir()
            first = source_index.index_files({"rtl": path}, root, cache=cache)["rtl"]
            second = source_index.index_files({"rtl": path}, root, cache=cache)["rtl"]
            self.assertEqual(first.hash, second.hash)
            self.assertEqual(first.offsets, second.offsets)
            with closing(sqlite3.connect(cache / "offsets-v1.sqlite")) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM offsets").fetchone()[0], 1)
                digest, lines, data = db.execute("SELECT digest,lines,data FROM offsets").fetchone()
                old_checksum = hashlib.sha256(digest.encode() + str(lines).encode() + data).hexdigest()
                db.execute("UPDATE offsets SET checksum=?", (old_checksum,))
                db.commit()
            with patch.object(source_index, "Source", wraps=source_index.Source) as rebuild:
                rebuilt = source_index.index_files({"rtl": path}, root, cache=cache)["rtl"]
                self.assertEqual(rebuild.call_count, 1)
                self.assertEqual(rebuilt.hash, first.hash)

    def test_rejected_source_does_not_hide_other_files_or_alias_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            good, bad = root / "good.sv", root / "bad.sv"
            good.write_bytes(b"module good; endmodule\n")
            bad.write_bytes(b"module bad;\rendmodule\n")
            cache = root / "cache"
            cache.mkdir()
            errors = {}
            sources = source_index.index_files(
                {"good": good, "bad": bad, "alias": bad}, root, cache=cache, source_errors=errors)
            self.assertEqual(set(sources), {"good"})
            self.assertEqual(set(errors), {"bad", "alias"})
            self.assertIn("standalone CR", errors["bad"]["message"])
            self.assertEqual(errors["bad"]["hash"], hashlib.sha256(bad.read_bytes()).hexdigest())

    def test_project_remains_browsable_with_unsupported_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "project"
            fixture = Path(__file__).resolve().parents[2] / "examples" / "sync_fifo"
            shutil.copytree(fixture, project)
            rtl = project / "rtl" / "sync_fifo.sv"
            with rtl.open("ab") as stream:
                stream.write(b"// unsupported\r")
            cache = root / "cache"
            cache.mkdir()
            with patch.object(source_index, "cache_dir", return_value=cache):
                model = model_loader.load(project)
            self.assertTrue(model.sources)
            self.assertFalse(model.complete)
            self.assertTrue(any("standalone CR" in d["message"] for d in model.diagnostics))
            with rtl.open("ab") as stream:
                stream.write(b"changed")
            with patch.object(source_index, "cache_dir", return_value=cache):
                changed = model_loader.load(project)
            self.assertNotEqual(model.snapshot_id, changed.snapshot_id)

    def test_publication_rejects_changes_to_unindexable_sources(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "project"
            fixture = Path(__file__).resolve().parents[2] / "examples" / "sync_fifo"
            shutil.copytree(fixture, project)
            rtl = project / "rtl" / "sync_fifo.sv"
            with rtl.open("ab") as stream:
                stream.write(b"// unsupported\r")
            cache = root / "cache"
            cache.mkdir()
            with patch.object(source_index, "cache_dir", return_value=cache):
                state = serve.State(SimpleNamespace(project=project))
                model = model_loader.load(project)
                with rtl.open("ab") as stream:
                    stream.write(b"changed")
                with self.assertRaises(source_index.Changed):
                    state.publish(model)
                self.assertFalse(state.versions)


if __name__ == "__main__":
    unittest.main()
