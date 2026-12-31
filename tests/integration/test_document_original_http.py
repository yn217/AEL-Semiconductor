"""Registered originals are read through a version-checked, read-only HTTP route."""
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import document_source
import model_loader
import serve


class DocumentOriginalHTTP(unittest.TestCase):
    def test_registered_docx_and_pdf_are_pinned_and_never_written(self):
        from pypdf import PdfWriter
        with TemporaryDirectory() as folder:
            project = Path(folder) / "project"
            shutil.copytree(ROOT / "examples/sync_fifo", project)
            docx, pdf = project / "specs/source.docx", project / "specs/source.pdf"
            with zipfile.ZipFile(docx, "w") as archive:
                archive.writestr("word/document.xml",
                    '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                    '<w:body><w:p><w:r><w:t>First</w:t></w:r></w:p>'
                    '<w:p><w:r><w:t>Second</w:t></w:r></w:p></w:body></w:document>')
            writer = PdfWriter()
            writer.add_blank_page(width=100, height=100)
            writer.add_blank_page(width=100, height=100)
            with pdf.open("wb") as stream:
                writer.write(stream)
            originals = {path: path.read_bytes() for path in (docx, pdf)}
            model = model_loader.load(project)
            ids = {}
            for source in (docx, pdf):
                name = source.relative_to(project).as_posix()
                destination = "specs/" + source.stem + "-" + source.suffix[1:] + ".md"
                report, _ = document_source.plan(model, name, destination)
                document_source.publish(model, name, destination, report["planDigest"])
                ids[source] = report["artifact"]["id"]
                model = model_loader.load(project)
            with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
                server.project = project
                server.state = serve.State(SimpleNamespace(project=project, profile=None, server_port=0,
                    task_providers=(), task_adapters={}, external_send_enabled=False))
                server.state.publish(model)
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    base = f"http://127.0.0.1:{server.server_port}"
                    for source in (docx, pdf):
                        aid = ids[source]
                        url = f"{base}/api/document-original/{model.snapshot_id}/{aid}"
                        with urlopen(url, timeout=10) as response:
                            self.assertEqual(response.read(), originals[source])
                            if source == docx:
                                self.assertIn("attachment", response.headers["Content-Disposition"])
                            else:
                                self.assertEqual(response.headers.get_content_type(), "application/pdf")
                        loc = model.records[aid]["documentSource"]["locations"][1]
                        with urlopen(f"{base}/api/document-location/{model.snapshot_id}/{aid}?line={loc['firstLine']}") as response:
                            data = json.load(response)
                        self.assertEqual(data["location"]["unit"], 2)
                    paragraph_url = f"{base}/api/document-paragraph/{model.snapshot_id}/{ids[docx]}"
                    with urlopen(paragraph_url + "?unit=2", timeout=10) as response:
                        paragraph = json.load(response)
                    self.assertEqual((paragraph["unit"], paragraph["text"]), (2, "Second"))
                    self.assertEqual(paragraph["documentHash"], model.records[ids[docx]]["documentSource"]["hash"])
                    self.assertEqual({p: p.read_bytes() for p in originals}, originals)
                    docx.write_bytes(b"changed outside Workbench")
                    with self.assertRaises(HTTPError) as error:
                        urlopen(paragraph_url + "?unit=2", timeout=10)
                    self.assertEqual(error.exception.code, 409)
                    pdf.write_bytes(b"changed outside Workbench")
                    with self.assertRaises(HTTPError) as error:
                        urlopen(f"{base}/api/document-original/{model.snapshot_id}/{ids[pdf]}")
                    self.assertEqual(error.exception.code, 409)
                finally:
                    server.shutdown()
                    thread.join(timeout=5)
