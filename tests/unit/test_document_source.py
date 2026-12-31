from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
import zipfile
from threading import Event
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import document_source as docs
import model_loader
import source_index


class DocumentTests(unittest.TestCase):
    def test_pdf_page_without_text_is_marked_without_claiming_ocr(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'scan.pdf'
            path.write_bytes(b'fixture')
            with patch.object(docs, 'document_units', return_value=iter(['text', '  '])):
                text, provenance = docs.extract(path)
            self.assertIn(b'<!-- PDF page 2 -->', text)
            self.assertIn(b'OCR was not performed', text)
            self.assertEqual([loc['unit'] for loc in provenance['locations']], [1, 2])

    def test_extract_streams_original_and_rejects_changes(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'source.docx'
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('word/document.xml',
                    '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                    '<w:p><w:r><w:t>Requirement</w:t></w:r></w:p></w:document>')
            expected = docs.file_hash(path)
            with patch.object(Path, 'read_bytes', side_effect=AssertionError('whole file read')):
                text, provenance = docs.extract(path)
            self.assertIn(b'Requirement', text)
            self.assertEqual(provenance['hash'], expected)

            def changed(stream, fmt):
                yield 'Requirement'
                path.write_bytes(b'changed')
            with patch.object(docs, 'document_units', side_effect=changed):
                with self.assertRaises(source_index.Changed):
                    docs.extract(path)

    def test_docx_moved_from_text_is_not_current_requirement(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'tracked.docx'
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('word/document.xml',
                    '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                    '<w:body><w:p><w:moveFrom><w:r><w:t>OLD TEXT</w:t></w:r></w:moveFrom></w:p>'
                    '<w:p><w:moveTo><w:r><w:t>NEW TEXT</w:t></w:r></w:moveTo></w:p></w:body></w:document>')
            text, provenance = docs.extract(path)
            self.assertNotIn(b'OLD TEXT', text)
            self.assertIn(b'NEW TEXT', text)
            self.assertEqual(len(provenance['locations']), 2)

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

    def test_pdf_page_text_layer_presence(self):
        from io import BytesIO
        from pypdf import PdfWriter
        content = b"BT /F1 12 Tf 10 100 Td (Requirement) Tj ET"
        text_pdf = (b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
                    b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
                    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]/Resources<</Font<</F1 4 0 R>>>>"
                    b"/Contents 5 0 R>>endobj\n"
                    b"4 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\n"
                    b"5 0 obj<</Length " + str(len(content)).encode() + b">>stream\n" + content +
                    b"\nendstream endobj\ntrailer<</Root 1 0 R>>\nstartxref\n0\n%%EOF\n")
        blank = BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        writer.write(blank)
        self.assertTrue(docs.pdf_page_has_text(text_pdf, 1))
        self.assertFalse(docs.pdf_page_has_text(blank.getvalue(), 1))

    def test_document_location_api_returns_version_page_and_leaves_original(self):
        import json
        from threading import Thread
        from types import SimpleNamespace
        from urllib.error import HTTPError
        from urllib.request import urlopen
        import serve
        from pypdf import PdfWriter
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "source.pdf"
            writer = PdfWriter()
            writer.add_blank_page(width=100, height=100)
            writer.add_blank_page(width=100, height=100)
            with path.open("wb") as stream:
                writer.write(stream)
            before = path.read_bytes()
            _, provenance = docs.extract(path)
            provenance["path"] = "source.pdf"
            snapshot = "a" * 64
            model = SimpleNamespace(snapshot_id=snapshot, sources={"ART-DOC-1": object()},
                                    records={"ART-DOC-1": {"documentSource": provenance}},
                                    stale={"ART-DOC-1"})
            with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
                server.project = root
                server.task_cache = root / "jobs.db"
                server.state = serve.State(server)
                server.state.versions = (model,)
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    base = f"http://127.0.0.1:{server.server_port}/api/document-location/{snapshot}/ART-DOC-1"
                    second = provenance["locations"][1]["firstLine"]
                    with urlopen(f"{base}?line={second}", timeout=10) as response:
                        data = json.load(response)
                    self.assertEqual(data["location"]["unit"], 2)
                    self.assertEqual(data["documentHash"], docs.file_hash(path))
                    self.assertEqual(data["format"], "pdf")
                    self.assertTrue(data["stale"])
                    self.assertIsNone(data["pageTextExtracted"])
                    with self.assertRaises(HTTPError) as error:
                        urlopen(f"{base}?line=abc", timeout=10)
                    self.assertEqual(error.exception.code, 400)
                finally:
                    server.shutdown()
                    thread.join(timeout=5)
            self.assertEqual(path.read_bytes(), before)

    def test_macro_and_external_link_parts_are_never_read_or_fetched(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'macro.docx'
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('word/document.xml',
                    '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                    '<w:p><w:r><w:t>Visible requirement</w:t></w:r></w:p></w:document>')
                archive.writestr('word/vbaProject.bin', b'MACRO_PAYLOAD')
                archive.writestr('word/_rels/document.xml.rels',
                    '<Relationships><Relationship Id="r1" TargetMode="External" '
                    'Target="http://example.invalid/x"/></Relationships>')
            before = path.read_bytes()
            text, provenance = docs.extract(path)
            self.assertIn(b'Visible requirement', text)
            self.assertNotIn(b'MACRO_PAYLOAD', text)
            self.assertNotIn(b'example.invalid', text)
            self.assertEqual(provenance['hash'], docs.file_hash(path))
            self.assertEqual(path.read_bytes(), before)

    def test_docx_doctype_and_entity_declarations_are_rejected(self):
        for xml in ('<!DOCTYPE w [<!ENTITY e "boom">]><w:document xmlns:w="http://x"><w:p><w:r><w:t>&e;</w:t></w:r></w:p></w:document>',
                    '<!doctype w><w:document xmlns:w="http://x"/>'):
            with TemporaryDirectory() as tmp:
                path = Path(tmp) / 'entity.docx'
                with zipfile.ZipFile(path, 'w') as archive:
                    archive.writestr('word/document.xml', xml)
                with self.assertRaisesRegex(ValueError, 'entities are forbidden'):
                    docs.extract(path)

    def test_encrypted_pdf_is_rejected_before_text_extraction(self):
        from pypdf import PdfWriter
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'secret.pdf'
            writer = PdfWriter()
            writer.add_blank_page(width=100, height=100)
            writer.encrypt('pw')
            with path.open('wb') as stream:
                writer.write(stream)
            with self.assertRaisesRegex(ValueError, 'Encrypted PDF'):
                docs.extract(path)

    def test_document_location_reports_unextracted_page_and_unresolved_line(self):
        import json
        from threading import Thread
        from types import SimpleNamespace
        from urllib.error import HTTPError
        from urllib.request import urlopen
        import serve
        from pypdf import PdfWriter
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "scan.pdf"
            writer = PdfWriter()
            writer.add_blank_page(width=100, height=100)
            with path.open("wb") as stream:
                writer.write(stream)
            _, provenance = docs.extract(path)
            provenance["path"] = "scan.pdf"
            snapshot = "b" * 64
            model = SimpleNamespace(snapshot_id=snapshot, sources={"ART-DOC-1": object()}, root=root,
                                    config={"roots": {"specs": ["."]}}, ignored=lambda _: False,
                                    records={"ART-DOC-1": {"documentSource": provenance}},
                                    stale=set())
            with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
                server.project = root
                server.task_cache = root / "jobs.db"
                server.state = serve.State(server)
                server.state.versions = (model,)
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    base = f"http://127.0.0.1:{server.server_port}/api/document-location/{snapshot}/ART-DOC-1"
                    with urlopen(f"{base}?line={provenance['locations'][0]['firstLine']}", timeout=10) as response:
                        data = json.load(response)
                    self.assertEqual(data["location"]["unit"], 1)
                    self.assertFalse(data["pageTextExtracted"])
                    self.assertFalse(data["stale"])
                    with urlopen(f"{base}?line=1", timeout=10) as response:
                        marker = json.load(response)
                    self.assertIsNone(marker["location"])
                    with self.assertRaises(HTTPError) as error:
                        urlopen(f"http://127.0.0.1:{server.server_port}/api/document-location/{'c' * 64}/ART-DOC-1?line=2",
                                timeout=10)
                    self.assertEqual(error.exception.code, 409)
                    path.write_bytes(path.read_bytes() + b"changed")
                    with urlopen(f"{base}?line={provenance['locations'][0]['firstLine']}", timeout=10) as response:
                        changed = json.load(response)
                    self.assertTrue(changed["stale"])
                    self.assertIsNone(changed["pageTextExtracted"])
                finally:
                    server.shutdown()
                    thread.join(timeout=5)

if __name__ == "__main__":
    unittest.main()
