from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
import zipfile
from threading import Event
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import document_source as docs
import model_loader
import source_index


class DocumentTests(unittest.TestCase):
    def test_verified_hashes_deduplicate_and_handle_missing(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.pdf"
            path.write_bytes(b"source document")
            missing = Path(tmp) / "missing.pdf"
            expected = docs.file_hash(path)
            with patch.object(docs, "file_hash", wraps=docs.file_hash) as hash_file:
                result = docs.verified_hashes([path, path, missing])
            self.assertEqual(result, {path: expected, missing: None})
            self.assertEqual(hash_file.call_count, 1)

    def test_verified_hashes_cancel_and_reject_changed_files(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.pdf"
            path.write_bytes(b"original")
            cancel = Event()
            cancel.set()
            with self.assertRaises(source_index.IndexCancelled):
                docs.verified_hashes([path], cancel)
            def changed(file, event):
                file.write_bytes(b"changed document")
                return "old digest"
            with patch.object(docs, "file_hash", side_effect=changed):
                self.assertIsNone(docs.verified_hashes([path])[path])

    def test_docx_provenance_and_staleness(self):
        with TemporaryDirectory() as tmp:
            project = Path(tmp) / "project"
            shutil.copytree(ROOT / "examples/sync_fifo", project)
            source = project / "specs" / "external.docx"
            xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   '<w:body><w:p><w:r><w:t>REQ-EXT-001</w:t></w:r></w:p>'
                   '<w:p><w:r><w:t>Keep data.</w:t></w:r></w:p></w:body></w:document>')
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("word/document.xml", xml)
            model = model_loader.load(project)
            report, text = docs.plan(model, "specs/external.docx", "specs/external.md")
            self.assertIn(b"Keep data.", text)
            self.assertEqual(report["artifact"]["documentSource"]["locations"][1]["unit"], 2)
            from project_write_lock import publication_lock, WriteBusy
            with publication_lock(project):
                with self.assertRaises(WriteBusy):
                    docs.publish(model, "specs/external.docx", "specs/external.md", report["planDigest"])
            self.assertFalse((project / "specs" / "external.md").exists())
            docs.publish(model, "specs/external.docx", "specs/external.md", report["planDigest"])
            current = model_loader.load(project)
            aid = report["artifact"]["id"]
            self.assertNotIn(aid, current.stale)
            with patch.object(docs, "file_hash", wraps=docs.file_hash) as hash_file:
                reused = model_loader.load(project, previous=current)
                hash_file.assert_not_called()
                verified = model_loader.load(project, previous=reused, verify=True)
                hash_file.assert_called_once()
            self.assertEqual(current.snapshot_id, verified.snapshot_id)
            source.write_bytes(b"changed")
            changed = model_loader.load(project, previous=verified)
            self.assertIn(aid, changed.stale)
            self.assertNotEqual(current.snapshot_id, changed.snapshot_id)

    def test_pdf_page_locations(self):
        from pypdf import PdfWriter
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.pdf"
            writer = PdfWriter()
            writer.add_blank_page(width=100, height=100)
            writer.add_blank_page(width=100, height=100)
            with path.open("wb") as stream:
                writer.write(stream)
            text, source = docs.extract(path)
            self.assertIn(b"PDF page 2", text)
            self.assertEqual(len(source["locations"]), 2)
            self.assertEqual(source["hash"], docs.file_hash(path))


if __name__ == "__main__":
    unittest.main()
