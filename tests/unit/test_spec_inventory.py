from pathlib import Path
import json
import hashlib
import shutil
import time
import sys
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import spec_inventory as inv


def make_pdf(path, kinds):
    """kinds: list of 'text' | 'blank' | 'image' | 'nocontent'."""
    objs, kids = [], []
    def add(body):
        objs.append(body)
        return len(objs)
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    img = add(b"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceGray "
              b"/BitsPerComponent 8 /Length 1 >>\nstream\n\x00\nendstream")
    pages_id = len(objs) + 1 + sum(1 if k == "nocontent" else 2 for k in kinds)
    for i, k in enumerate(kinds, 1):
        xo = f" /XObject << /Im1 {img} 0 R >>" if k == "image" else ""
        res = f"<< /Font << /F1 {font} 0 R >>{xo} >>".encode()
        if k == "nocontent":
            content = None
        else:
            data = {"text": f"BT /F1 12 Tf 10 10 Td (Page {i}) Tj ET".encode(),
                    "blank": b" ", "image": b"q 10 0 0 10 0 0 cm /Im1 Do Q"}[k]
            content = add(b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream")
        extra = b"" if content is None else b" /Contents %d 0 R" % content
        kids.append(add(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 100 100] /Resources " % pages_id
                        + res + extra + b" >>"))
    assert add(b"<< /Type /Pages /Count %d /Kids [%s] >>" % (
        len(kids), b" ".join(b"%d 0 R" % k for k in kids))) == pages_id
    cat = add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id)
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Root %d 0 R /Size %d >>\nstartxref\n%d\n%%%%EOF\n" % (cat, len(objs) + 1, xref)
    path.write_bytes(bytes(out))


def make_docx(path, body, extra_entries=()):
    xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           f'<w:body>{body}</w:body></w:document>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", xml)
        for name, data in extra_entries:
            z.writestr(name, data)


def para(text):
    return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"


class InventoryTests(unittest.TestCase):
    def test_markdown_streaming_sparse_blocks_and_cancel(self):
        import io
        count = inv.MD_BLOCK_LINES
        raw = (b'first\r\n' * count + b'ignored\n' * count + '末尾\r\nlast'.encode())
        result = dict(inv._markdown_units(io.BytesIO(raw), [1, 3]))
        self.assertEqual(set(result), {1, 3})
        self.assertEqual(result[1], inv._text_unit('\n'.join(['first'] * count), firstLine=1, lastLine=count))
        self.assertEqual(result[3], inv._text_unit('末尾\nlast', firstLine=2 * count + 1, lastLine=2 * count + 2))
        self.assertEqual(dict(inv._markdown_units(io.BytesIO(b''), [1]))[1],
                         inv._text_unit('', firstLine=1, lastLine=0))
        cancel = Event()
        cancel.set()
        self.assertEqual(list(inv._markdown_units(io.BytesIO(raw), [1], cancel)), [])

    def test_original_pdf_checks_registered_hash(self):
        path = self.root / "specs" / "original.pdf"
        make_pdf(path, ["text", "image"])
        report = self.run_inv()
        shutil.copytree(self.root / "ledger", self.root / ".sael" / "inventory")
        doc_id = self.doc(report, "original.pdf")["documentId"]
        self.assertEqual(inv.original_pdf(self.root, doc_id), path.read_bytes())
        path.write_bytes(path.read_bytes() + b"changed")
        with self.assertRaises(ValueError):
            inv.original_pdf(self.root, doc_id)
        with self.assertRaises(KeyError):
            inv.original_pdf(self.root, "UNKNOWN")

    def test_inventory_job_cancel_and_scope(self):
        entered = Event()
        def run_until_cancel(root, *, cancel_event, profile_id):
            entered.set()
            cancel_event.wait(3)
            return dict(summary={}, inventoryId="INV")
        jobs = inv.InventoryJobs()
        with patch.object(inv, "run", side_effect=run_until_cancel):
            jid = jobs.start(self.root, "snap", "default")
            self.assertTrue(entered.wait(2))
            with self.assertRaises(ValueError):
                jobs.start(self.root, "snap", "default")
            with self.assertRaises(KeyError):
                jobs.status(jid, self.root, "other")
            self.assertTrue(jobs.status(jid, self.root, "snap", cancel=True)["cancelRequested"])
            deadline = time.monotonic() + 3
            while jobs.status(jid, self.root, "snap")["state"] == "RUNNING" and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertEqual(jobs.status(jid, self.root, "snap")["state"], "CANCELLED")

    def test_inventory_view_pages_and_missing_ledger(self):
        self.assertFalse(inv.inventory_page(self.root)["available"])
        (self.root / "specs" / "view.md").write_text("line\n" * 600, encoding="utf8")
        report = self.run_inv()
        shutil.copytree(self.root / "ledger", self.root / ".sael" / "inventory")
        doc_id = self.doc(report, "view.md")["documentId"]
        docs = inv.inventory_page(self.root, limit=1)
        self.assertEqual(docs["documents"][0]["documentId"], doc_id)
        units = inv.inventory_page(self.root, doc_id, limit=1)
        self.assertEqual(units["total"], 2)
        self.assertEqual(units["nextOffset"], 1)
        self.assertEqual(inv.inventory_page(self.root, doc_id, offset=1)["units"][0]["unit"], 2)
        with self.assertRaises(ValueError):
            inv.inventory_page(self.root, limit=201)

    def test_resume_rejects_changed_parser_and_recovers_torn_tail(self):
        (self.root / "specs" / "r.md").write_text("line\n" * 600, encoding="utf8")
        first = self.run_inv(max_units=1)
        self.assertEqual(self.doc(first, "r.md")["status"], "PARTIAL")
        path = self.root / "ledger" / inv.UNITS
        with path.open("ab") as stream:
            stream.write(b'{"torn":')
        resumed = self.run_inv()
        self.assertEqual(self.doc(resumed, "r.md")["status"], "IMPORTED")
        self.assertEqual(self.run_inv()["reprocessedUnits"], 0)
        with patch.object(inv, "PARSER_VERSION", "next"):
            changed = self.run_inv()
        self.assertNotEqual(self.doc(changed, "r.md")["processingKey"], self.doc(first, "r.md")["processingKey"])
        self.assertEqual(changed["reprocessedUnits"], 2)
        self.assertEqual(len(self.doc(changed, "r.md")["units"]), 2)
        records = [json.loads(line) for line in path.read_text().splitlines() if not line.startswith('{"torn":')]
        self.assertEqual(len({r["processingKey"] for r in records}), 2)

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "specs").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def run_inv(self, **kw):
        return inv.run(self.root, ("specs",), ledger_dir=self.root / "ledger", **kw)

    def doc(self, report, name):
        return next(d for d in report["documents"] if d["relativePath"] == "specs/" + name)

    def test_large_pdf_complete_page_set(self):
        make_pdf(self.root / "specs" / "big.pdf", ["text"] * 500)
        d = self.doc(self.run_inv(), "big.pdf")
        self.assertEqual(d["status"], "IMPORTED")
        self.assertEqual([u["unit"] for u in d["units"]], list(range(1, 501)))
        self.assertEqual(d["verification"], dict(missing=[], duplicate=[], outOfRange=[]))

    def test_verify_detects_missing_duplicate_out_of_range(self):
        doc = dict(expectedUnitCount=2000)
        results = [dict(unit=n) for n in range(1, 2001) if n != 7] + [dict(unit=9), dict(unit=2001)]
        self.assertEqual(inv.verify_units(doc, results),
                         dict(missing=[7], duplicate=[9], outOfRange=[2001]))

    def test_blank_image_unknown_distinguished(self):
        make_pdf(self.root / "specs" / "m.pdf", ["text", "image", "nocontent", "blank"])
        units = self.doc(self.run_inv(), "m.pdf")["units"]
        self.assertEqual([u["status"] for u in units],
                         ["EXTRACTED", "IMAGE_ONLY", "EMPTY_CONFIRMED", "EMPTY_UNKNOWN"])

    def test_resume_after_interruption_does_not_duplicate(self):
        make_pdf(self.root / "specs" / "r.pdf", ["text"] * 10)
        first = self.doc(self.run_inv(max_units=4), "r.pdf")
        self.assertEqual(first["status"], "PARTIAL")
        self.assertEqual(first["unprocessedRanges"], [[5, 10]])
        second = self.run_inv()
        d = self.doc(second, "r.pdf")
        self.assertEqual(d["status"], "IMPORTED")
        self.assertEqual(second["reprocessedUnits"], 6)
        lines = (self.root / "ledger" / inv.UNITS).read_text().splitlines()
        self.assertEqual(len(lines), 10)
        third = self.run_inv()
        self.assertEqual(third["reprocessedUnits"], 0)
        self.assertEqual(len((self.root / "ledger" / inv.UNITS).read_text().splitlines()), 10)

    def test_cancel_marks_cancelled_and_resumable(self):
        make_pdf(self.root / "specs" / "c.pdf", ["text"] * 3)
        ev = Event()
        ev.set()
        d = self.doc(self.run_inv(cancel_event=ev), "c.pdf")
        self.assertEqual(d["status"], "CANCELLED")
        self.assertEqual(self.doc(self.run_inv(), "c.pdf")["status"], "IMPORTED")

    def test_dry_run_writes_nothing(self):
        make_pdf(self.root / "specs" / "d.pdf", ["text"] * 3)
        report = self.run_inv(dry_run=True)
        self.assertFalse((self.root / "ledger").exists())
        self.assertEqual(self.doc(report, "d.pdf")["pendingUnits"], 3)

    def test_unsupported_encrypted_corrupt_blocked_and_listed(self):
        (self.root / "specs" / "t.xlsx").write_bytes(b"x")
        (self.root / "specs" / "bad.pdf").write_bytes(b"not a pdf")
        (self.root / "specs" / "bad.docx").write_bytes(b"not a zip")
        report = self.run_inv()
        self.assertEqual(self.doc(report, "t.xlsx")["status"], "UNSUPPORTED")
        unsupported = self.doc(report, "t.xlsx")
        self.assertEqual(unsupported["sha256"], hashlib.sha256(b"x").hexdigest())
        self.assertEqual(unsupported["byteLength"], 1)
        self.assertEqual(self.doc(report, "bad.pdf")["status"], "FAILED")
        self.assertEqual(self.doc(report, "bad.docx")["diagnostics"][0]["code"], "CORRUPT")
        from pypdf import PdfWriter
        writer = PdfWriter()
        writer.add_blank_page(100, 100)
        writer.encrypt("pw")
        with (self.root / "specs" / "enc.pdf").open("wb") as f:
            writer.write(f)
        d = self.doc(self.run_inv(), "enc.pdf")
        self.assertEqual((d["status"], d["diagnostics"][0]["code"]), ("BLOCKED", "ENCRYPTED"))

    def test_size_limit_blocked(self):
        make_pdf(self.root / "specs" / "s.pdf", ["text"])
        old = inv.MAX_DOCUMENT
        inv.MAX_DOCUMENT = 10
        try:
            d = self.doc(self.run_inv(), "s.pdf")
        finally:
            inv.MAX_DOCUMENT = old
        self.assertEqual((d["status"], d["diagnostics"][0]["code"]), ("BLOCKED", "LIMIT_EXCEEDED"))

    def test_docx_structure_diagnostics_and_xxe(self):
        make_docx(self.root / "specs" / "a.docx",
                  para("one") + "<w:tbl><w:tr><w:tc>" + para("cell") + "</w:tc></w:tr></w:tbl>"
                  "<w:r><w:drawing/></w:r>")
        d = self.doc(self.run_inv(), "a.docx")
        self.assertEqual(d["status"], "IMPORTED")
        self.assertEqual(d["unitKind"], "structure")
        self.assertEqual(d["pageCount"], "unknown")
        codes = {x["code"] for x in d["diagnostics"]}
        self.assertTrue({"TABLE_UNSTRUCTURED", "FIGURE_NOT_EXTRACTED"} <= codes)
        (self.root / "specs" / "x.docx").unlink(missing_ok=True)
        xml = '<!DOCTYPE d [<!ENTITY e "v">]><w:document xmlns:w="http://x"/>'
        with zipfile.ZipFile(self.root / "specs" / "x.docx", "w") as z:
            z.writestr("word/document.xml", xml)
        self.assertEqual(self.doc(self.run_inv(), "x.docx")["diagnostics"][0]["code"], "XML_ENTITY")

    def test_markdown_ranges_and_alias_and_revision_history(self):
        (self.root / "specs" / "a.md").write_text("\n".join(f"L{i}" for i in range(1200)))
        (self.root / "specs" / "b.md").write_text("\n".join(f"L{i}" for i in range(1200)))
        report = self.run_inv()
        a = self.doc(report, "a.md")
        self.assertEqual(a["expectedUnitCount"], 3)
        self.assertEqual(a["units"][2]["firstLine"], 1001)
        self.assertEqual(a["aliasCandidates"], ["specs/b.md"])
        self.assertNotEqual(a["documentId"], self.doc(report, "b.md")["documentId"])
        (self.root / "specs" / "a.md").write_text("changed")
        report = self.run_inv()
        self.assertEqual(len(report["history"]), 1)
        self.assertNotEqual(self.doc(report, "a.md")["revisionId"], a["revisionId"])

    def test_source_unchanged_and_path_escape(self):
        make_pdf(self.root / "specs" / "p.pdf", ["text"])
        before = (self.root / "specs" / "p.pdf").read_bytes()
        outside = TemporaryDirectory()
        try:
            (Path(outside.name) / "o.md").write_text("x")
            link = self.root / "specs" / "link.md"
            try:
                link.symlink_to(Path(outside.name) / "o.md")
            except (OSError, NotImplementedError):
                link = None
            report = self.run_inv(files=[str(Path(outside.name) / "o.md")])
        finally:
            outside.cleanup()
        codes = [d["code"] for d in report["discovery"]]
        self.assertIn("PATH_ESCAPE", codes)
        self.assertNotIn("o.md", [Path(d["relativePath"]).name for d in report["documents"]])
        self.assertEqual((self.root / "specs" / "p.pdf").read_bytes(), before)

    def test_changed_during_read_is_stale(self):
        make_pdf(self.root / "specs" / "ch.pdf", ["text"])
        real = inv.checked_hash
        def mutate(root, rel, limit, cancel_event=None, output=None):
            h = real(root, rel, limit, cancel_event, output)
            path = root / rel
            path.write_bytes(path.read_bytes() + b"\n%x")
            return h
        inv.checked_hash = mutate
        try:
            d = self.doc(self.run_inv(), "ch.pdf")
        finally:
            inv.checked_hash = real
        self.assertEqual((d["status"], d["diagnostics"][0]["code"]), ("STALE", "CHANGED_DURING_READ"))

    FIXTURE_HASHES = {
        500: "fa622e57dfefec0913fb8941b5f5dcb2cac8a4f452ef16599b1b0a1845c6d4d6",
        1000: "288dc07a3d5090b98ff26ca359b57667fbe65ea1bd8b5aa812aeb5df3b5262c9",
        2000: "93b1082b3cd6b33e211a39a5af06cdbdfcc52b0fa7ff6cd1f5e41abfbc23739b",
    }

    def test_fixed_fixtures_have_recorded_hashes(self):
        import hashlib
        for pages, expected in self.FIXTURE_HASHES.items():
            make_pdf(self.root / "specs" / f"f{pages}.pdf", ["text"] * pages)
            self.assertEqual(hashlib.sha256((self.root / "specs" / f"f{pages}.pdf").read_bytes()).hexdigest(),
                             expected, pages)

    def test_2000_page_fixture_detects_lost_and_duplicate_pages(self):
        make_pdf(self.root / "specs" / "g.pdf", ["text"] * 2000)
        d = self.doc(self.run_inv(), "g.pdf")
        self.assertEqual((d["status"], d["expectedUnitCount"], len(d["units"])), ("IMPORTED", 2000, 2000))
        path = self.root / "ledger" / inv.UNITS
        lines = path.read_text().splitlines()
        dropped = [ln for ln in lines if json.loads(ln)["unit"] != 1234]
        self.assertEqual(len(dropped), 1999)
        path.write_text("\n".join(dropped) + "\n")
        report = self.run_inv()
        self.assertEqual(report["reprocessedUnits"], 1)
        self.assertEqual(self.doc(report, "g.pdf")["status"], "IMPORTED")
        results = self.doc(report, "g.pdf")["units"]
        self.assertEqual(inv.verify_units(dict(expectedUnitCount=2000), results[:-1] + [results[5]]),
                         dict(missing=[2000], duplicate=[6], outOfRange=[]))

    def test_same_document_id_for_different_sources_is_conflict(self):
        (self.root / "specs" / "a.md").write_text("A")
        (self.root / "specs" / "b.md").write_text("B")
        real = inv._id
        inv._id = lambda prefix, text, n: "DOC-SAME" if prefix == "DOC" else real(prefix, text, n)
        try:
            report = self.run_inv()
        finally:
            inv._id = real
        for d in report["documents"]:
            self.assertEqual(d["status"], "BLOCKED")
            self.assertIn("ID_CONFLICT", [x["code"] for x in d["diagnostics"]])
            self.assertNotIn("units", d)

    def test_reference_rejects_conflicting_source_id_and_path(self):
        docs = [dict(documentId='A', relativePath='a.md', revisionId='A1', sha256='a', status='REGISTERED'),
                dict(documentId='B', relativePath='b.md', revisionId='B1', sha256='b', status='REGISTERED')]
        refs = [dict(fromDocumentId='A', fromPath='b.md', relativePath='a.md', referenceText='ref')]
        listed, unresolved = inv.resolve_references(refs, docs)
        self.assertEqual(listed[0]['status'], 'UNRESOLVED')
        self.assertFalse(listed[0]['retrievable'])
        self.assertEqual(len(unresolved), 1)

    def test_references_recorded_and_unresolved_kept(self):
        (self.root / "specs" / "a.md").write_text("see Interface Spec Rev.B")
        (self.root / "specs" / "i.md").write_text("iface")
        refs = [dict(fromPath="specs/a.md", referenceText="Interface Spec", version="Rev.A",
                     relativePath="specs/i.md"),
                dict(fromPath="specs/a.md", referenceText="Interface Spec Rev.B", version="Rev.B",
                     relativePath="specs/missing.md"),
                dict(fromPath="specs/a.md", referenceText="Vendor Doc")]
        report = self.run_inv(references=refs)
        a = self.doc(report, "a.md")
        listed = report["referenceDocuments"]
        self.assertEqual([r["status"] for r in listed], ["RESOLVED", "UNRESOLVED", "UNRESOLVED"])
        self.assertEqual(listed[0]["targetRevisionId"], self.doc(report, "i.md")["revisionId"])
        self.assertEqual(listed[1]["declaredVersion"], "Rev.B")
        self.assertFalse(listed[2]["retrievable"])
        self.assertEqual([u["referenceText"] for u in report["unresolvedReferences"]],
                         ["Interface Spec Rev.B", "Vendor Doc"])
        self.assertTrue(all(u["fromDocumentId"] == a["documentId"] for u in report["unresolvedReferences"]))
        self.assertEqual(self.run_inv()["unresolvedReferences"], [])

    def test_manifest_identity_and_acquisition_fields(self):
        (self.root / "specs" / "a.md").write_text("A")
        first = self.run_inv(project_id="FIFO", profile_id="p1", now="2026-01-01T00:00:00Z")
        self.assertEqual((first["projectId"], first["profileId"], first["acquiredAt"]),
                         ("FIFO", "p1", "2026-01-01T00:00:00Z"))
        self.assertEqual(self.doc(first, "a.md")["acquiredAt"], "2026-01-01T00:00:00Z")
        for key, prefix in (("inventoryId", "INV-"), ("snapshotId", "SNAP-")):
            self.assertTrue(first[key].startswith(prefix))
        again = self.run_inv(project_id="FIFO", profile_id="p1", now="2026-02-02T00:00:00Z")
        self.assertEqual((again["snapshotId"], again["inventoryId"]), (first["snapshotId"], first["inventoryId"]))
        (self.root / "specs" / "a.md").write_text("B")
        self.assertNotEqual(self.run_inv(project_id="FIFO", profile_id="p1")["snapshotId"], first["snapshotId"])
        stored = json.loads((self.root / "ledger" / inv.LEDGER).read_text())
        self.assertIn("unresolvedReferences", stored)

    def test_unit_elapsed_time_recorded(self):
        make_pdf(self.root / "specs" / "t.pdf", ["text"] * 2)
        self.assertTrue(all(u["elapsedMs"] >= 0 for u in self.doc(self.run_inv(), "t.pdf")["units"]))

    def test_manifest_written_atomically_and_notice(self):
        (self.root / "specs" / "a.md").write_text("# REQ-1\n")
        report = self.run_inv()
        stored = json.loads((self.root / "ledger" / inv.LEDGER).read_text())
        self.assertEqual(stored["summary"], report["summary"])
        self.assertFalse(list((self.root / "ledger").glob("*.tmp")))
        self.assertIn("not semantic", stored["notice"])


if __name__ == "__main__":
    unittest.main()
