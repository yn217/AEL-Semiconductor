
import sys as _fixture_sys
from pathlib import Path as _FixturePath
_fixture_sys.path.insert(0, str(_FixturePath(__file__).resolve().parents[1]))
from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
import unittest
from threading import Event
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import document_structure as ds

MD = """# 4 Write

Reset中はWrite要求を受理しない。[^1]

Table 4-1 Write受理条件

| Full | Reset | WR | Accept |
|------|-------|----|--------|
| 0 | 0 | 1 | 1 |
| 1 | 0 | 1 | 0 |
| X | 1 | X |   |

[^1]: XはDon't care。

```
# not a heading
| a | b |
|---|---|
```

![wave](wave.png)

$$
a^2 + b^2
$$

<div>raw html</div>

- item one
  - nested
"""

W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" ' \
       'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" ' \
       'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" ' \
       'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
DOCX_BODY = (
    '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Intro</w:t></w:r></w:p>'
    '<w:p><w:r><w:t>See note</w:t></w:r><w:r><w:footnoteReference w:id="2"/></w:r>'
    '<w:ins><w:r><w:t> added</w:t></w:r></w:ins><w:del><w:r><w:delText> gone</w:delText></w:r></w:del></w:p>'
    '<w:tbl>'
    '<w:tr><w:trPr><w:tblHeader/></w:trPr><w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr><w:p><w:r><w:t>Head</w:t></w:r></w:p></w:tc></w:tr>'
    '<w:tr><w:tc><w:tcPr><w:vMerge w:val="restart"/></w:tcPr><w:p><w:r><w:t>A</w:t></w:r></w:p>'
    '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>inner</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:tc>'
    '<w:tc><w:p/></w:tc></w:tr>'
    '<w:tr><w:tc><w:tcPr><w:vMerge/></w:tcPr><w:p/></w:tc><w:tc><w:p><w:r><w:t>B</w:t></w:r></w:p></w:tc></w:tr>'
    '</w:tbl>'
    '<w:p><w:r><w:drawing><a:blip r:embed="rId5"/></w:drawing></w:r></w:p>'
    '<w:p><m:oMath><m:r><m:t>x+y</m:t></m:r></m:oMath></w:p>'
    '<w:sdt><w:sdtContent/></w:sdt>')


def make_docx(path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f'<w:document {W_NS}><w:body>{DOCX_BODY}</w:body></w:document>')
        z.writestr("word/footnotes.xml", f'<w:footnotes {W_NS}><w:footnote w:id="0" w:type="separator"><w:p/></w:footnote>'
                   '<w:footnote w:id="2"><w:p><w:r><w:t>X is don\'t care</w:t></w:r></w:p></w:footnote></w:footnotes>')
        z.writestr("word/_rels/document.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId5" Target="https://example.invalid/x.png" TargetMode="External"/></Relationships>')
        z.writestr("word/comments.xml", f'<w:comments {W_NS}/>')
        z.writestr("word/customXml/item1.xml", "<x/>")


def make_pdf(path, pages):
    """pages: text, None (blank, rotated 90) or dict(stream, rotate, image, link). Minimal hand-built PDF."""
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", None, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids, image_no = [], None
    if any(isinstance(p, dict) and p.get("image") for p in pages):
        objs.append(b"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceGray "
                    b"/BitsPerComponent 8 /Length 1 >>\nstream\n\x80\nendstream")
        image_no = len(objs)
    for spec in pages:
        if spec is None:
            spec = dict(stream=None, rotate=90)
        elif isinstance(spec, str):
            spec = dict(stream=f"BT /F1 12 Tf 20 100 Td ({spec}) Tj ET")
        page_no = len(objs) + 1
        kids.append(f"{page_no} 0 R")
        objs.append(None)
        refs = ""
        if spec.get("stream") is not None:
            stream = spec["stream"].encode("latin-1")
            objs.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
            refs += f" /Contents {len(objs)} 0 R"
        if spec.get("link"):
            objs.append(f"<< /Type /Annot /Subtype /Link /Rect {spec['link']} /A << /S /URI /URI (http://x.invalid) >> >>"
                        .encode())
            refs += f" /Annots [{len(objs)} 0 R]"
        xobj = f" /XObject << /Im1 {image_no} 0 R >>" if spec.get("image") else ""
        objs[page_no - 1] = (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Rotate {spec.get('rotate', 0)} "
                             f"/Resources << /Font << /F1 3 0 R >>{xobj} >>{refs} >>").encode()
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>".encode()
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for o in offsets:
        out += f"{o:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))


def kinds(manifest, kind):
    return [e for e in manifest["elements"] if e["kind"] == kind]


class MarkdownTests(unittest.TestCase):
    def test_oversized_source_does_not_report_empty_hash_as_stale(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'large.md'
            path.write_text('oversized', encoding='utf-8')
            with patch.object(ds, 'MAX_DOCUMENT', 1):
                result = ds.decompose(path, expected_hash='a' * 64)
            self.assertEqual(result['status'], 'FAILED')
            self.assertIsNone(result['source']['hash'])
            self.assertEqual(result['source']['size'], path.stat().st_size)
            self.assertIn({'code': 'HASH_NOT_COMPUTED_SIZE_LIMIT'}, result['diagnostics'])

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.path = Path(self.tmp.name) / "spec.md"
        self.path.write_text(MD, encoding="utf-8", newline="\n")
        self.m = ds.decompose(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_expected_element_set_is_independent_of_parser_output(self):
        expected = {"SECTION": 1, "TABLE": 1, "TABLE_ROW": 4, "TABLE_CELL": 16, "CODE_BLOCK": 1, "FIGURE": 1,
                    "EQUATION": 1, "FOOTNOTE": 1, "UNKNOWN_REGION": 1, "LIST_ITEM": 2, "PARAGRAPH": 2, "REFERENCE": 1}
        counts = {k: v for k, v in self.m["summary"]["elementCounts"].items() if k in expected}
        self.assertEqual(counts, expected)

    def test_code_fence_content_is_not_decomposed(self):
        self.assertEqual(len(kinds(self.m, "SECTION")), 1)
        self.assertEqual(len(kinds(self.m, "TABLE")), 1)
        self.assertIn("# not a heading", kinds(self.m, "CODE_BLOCK")[0]["text"])

    def test_unicode_separator_does_not_shift_markdown_source_lines(self):
        raw = '本文\u2028続き😀\r\n\r\n# 要求\r\n本文\r\n'
        self.path.write_bytes(raw.encode('utf8'))
        manifest = ds.decompose(self.path)
        section = kinds(manifest, 'SECTION')[0]
        self.assertEqual(section['locator']['startLine'], 3)
        self.assertEqual(raw[section['locator']['startChar']:section['locator']['endChar']], '# 要求')
        self.assertEqual(manifest['coverage']['uncoveredLines'], [])

    def test_table_rows_keep_headers_footnote_and_empty_cells(self):
        table = kinds(self.m, "TABLE")[0]
        rows = [e for e in kinds(self.m, "TABLE_ROW")]
        self.assertTrue(rows[0]["isHeader"])
        last = rows[-1]
        foot = kinds(self.m, "FOOTNOTE")[0]["localId"]
        self.assertEqual(last["contextRefs"][0], table["localId"])
        self.assertEqual(len(last["contextRefs"]), 1 + 4)
        cells = [e for e in kinds(self.m, "TABLE_CELL") if e["parentLocalId"] == last["localId"]]
        self.assertEqual([c["text"] for c in cells], ["X", "1", "X", ""])
        self.assertTrue(cells[3]["isEmpty"])
        self.assertEqual(cells[3]["columnHeader"], "Accept")
        self.assertNotIn(foot, rows[0].get("contextRefs", []))
        ref = kinds(self.m, "REFERENCE")[0]
        self.assertEqual(ref["targetCandidates"], [foot])

    def test_unparsed_html_is_kept_and_summary_never_claims_semantic_completion(self):
        unknown = kinds(self.m, "UNKNOWN_REGION")[0]
        self.assertEqual(unknown["reason"], "HTML_EMBEDDED_UNSUPPORTED")
        self.assertEqual(self.m["summary"]["decomposition"], "COMPLETE_WITH_UNPARSED")
        self.assertEqual(self.m["summary"]["semanticAnalysis"], "NOT_PERFORMED")

    def test_every_nonblank_line_is_covered_once_and_offsets_roundtrip(self):
        cov = self.m["coverage"]
        self.assertEqual((cov["uncoveredLines"], cov["multiplyCoveredLines"], cov["duplicateIds"],
                          cov["danglingReferences"]), ([], [], [], []))
        text = MD
        for e in self.m["elements"]:
            loc = e["locator"]
            if e["kind"] in ("PARAGRAPH", "TABLE_CELL", "SECTION", "LIST_ITEM") and "startChar" in loc:
                raw = text[loc["startChar"]:loc["endChar"]]
                if e["kind"] == "SECTION":
                    self.assertIn(e["text"], raw)
                else:
                    self.assertEqual(raw, e["text"])
        paragraph = kinds(self.m, "PARAGRAPH")[0]["localId"]
        self.assertIn(paragraph, ds.elements_at(self.m, line=3))

    def test_deterministic_and_stale_detection(self):
        again = ds.decompose(self.path)
        self.assertEqual(json.dumps(self.m, sort_keys=True), json.dumps(again, sort_keys=True))
        self.assertEqual(ds.decompose(self.path, expected_hash=self.m["source"]["hash"])["status"], "DECOMPOSED")
        with self.assertRaises(ds.StaleSource):
            ds.decompose(self.path, expected_hash="0" * 64)

    def test_unclosed_fence_and_unresolved_footnote_are_diagnosed(self):
        self.path.write_text("Text[^9] here\n\n```\ncode\n", encoding="utf-8")
        m = ds.decompose(self.path)
        codes = {d["code"] for d in m["diagnostics"]}
        self.assertEqual(codes, {"UNCLOSED_CODE_FENCE", "UNRESOLVED_FOOTNOTE_REFERENCE"})

    def test_unsupported_and_corrupt_inputs_become_failed_manifest(self):
        xlsx = Path(self.tmp.name) / "a.xlsx"
        xlsx.write_bytes(b"x")
        bad = Path(self.tmp.name) / "bad.docx"
        bad.write_bytes(b"not a zip")
        for p, reason in ((xlsx, "UNSUPPORTED_FORMAT"), (bad, "PARSE_FAILED:BadZipFile")):
            m = ds.decompose(p)
            self.assertEqual(m["status"], "FAILED")
            self.assertEqual(kinds(m, "UNKNOWN_REGION")[0]["reason"], reason)
            self.assertEqual(m["summary"]["unparsedRegions"], 1)


class DocxTests(unittest.TestCase):
    def test_builder_stops_when_cancelled(self):
        cancel = Event()
        builder = ds.Builder(cancel)
        builder.add('PARAGRAPH', None, {}, 'before')
        cancel.set()
        with self.assertRaises(ds.DecompositionCancelled):
            builder.add('PARAGRAPH', None, {}, 'after')
        self.assertEqual(len(builder.elements), 1)

    def test_embedded_media_hash_stream_and_limit(self):
        import hashlib
        import io
        import zipfile
        data = b'media' * 250000
        with zipfile.ZipFile(io.BytesIO(), 'w') as archive:
            archive.writestr('word/media/image.bin', data)
            info = archive.getinfo('word/media/image.bin')
            self.assertEqual(ds._archive_hash(archive, info), hashlib.sha256(data).hexdigest())
            with patch.object(ds, 'MAX_IMAGE_BYTES', 10):
                self.assertIsNone(ds._archive_hash(archive, info))

    def test_docx_structure(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "s.docx"
            make_docx(path)
            m = ds.decompose(path)
            self.assertEqual(m["status"], "DECOMPOSED")
            self.assertEqual(m["coverage"]["danglingReferences"], [])
            order = [e["locator"]["path"] for e in m["elements"] if e["locator"].get("path", "").count("/") == 1
                     and e["locator"]["path"].startswith("body/") and e["kind"] != "REFERENCE"]
            self.assertEqual(order, ["body/p[1]", "body/p[2]", "body/tbl[1]", "body/p[3]", "body/p[4]", "body/sdt[1]"])
            para = kinds(m, "PARAGRAPH")[0]
            self.assertEqual(para["text"], "See note added")
            self.assertEqual(para["trackedChanges"]["deleted"], [" gone"])
            ref = kinds(m, "REFERENCE")[0]
            self.assertEqual(ref["targetCandidates"], [kinds(m, "FOOTNOTE")[0]["localId"]])
            self.assertEqual(kinds(m, "FOOTNOTE")[0]["text"], "X is don't care")
            head = [c for c in kinds(m, "TABLE_CELL") if c["text"] == "Head"][0]
            self.assertEqual(head["colSpan"], 2)
            origin = [c for c in kinds(m, "TABLE_CELL") if c["text"] == "A"][0]
            self.assertEqual(origin["rowSpan"], 2)
            cells = kinds(m, "TABLE_CELL")
            self.assertEqual(len(cells), 5)  # Head, A, empty, B, inner (merge continuation is not a duplicate cell)
            self.assertEqual(len(kinds(m, "TABLE")), 2)
            nested = [t for t in kinds(m, "TABLE") if t["parentLocalId"] == origin["localId"]]
            self.assertEqual(len(nested), 1)
            figure = kinds(m, "FIGURE")[0]
            self.assertEqual((figure["targetMode"], figure["quality"]), ("External", "VISUAL_ONLY"))
            self.assertIn("EXTERNAL_RELATIONSHIP_NOT_FETCHED", figure["diagnostics"])
            self.assertEqual(kinds(m, "EQUATION")[0]["text"], "x+y")
            reasons = {e["reason"] for e in kinds(m, "UNKNOWN_REGION")}
            self.assertEqual(reasons, {"BODY_NODE_UNSUPPORTED:sdt", "PART_NOT_DECOMPOSED"})
            self.assertEqual(kinds(m, "DOCUMENT")[0]["pageNumbers"], "NOT_AVAILABLE")
            self.assertEqual(json.dumps(m, sort_keys=True), json.dumps(ds.decompose(path), sort_keys=True))


class PdfTests(unittest.TestCase):
    def test_pdf_stream_and_changed_source_rejected(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'source.pdf'
            make_pdf(path, ['Requirement'])
            parse = ds._pdf
            def change_after_parse(builder, stream, *args):
                self.assertTrue(stream.seekable())
                result = parse(builder, stream, *args)
                with path.open('ab') as output:
                    output.write(b'\n')
                return result
            with patch.object(ds, '_pdf', side_effect=change_after_parse):
                with self.assertRaises(ds.StaleSource):
                    ds.decompose(path)

    def test_cancel_preserves_confirmed_pages_without_publishing_manifest(self):
        with TemporaryDirectory() as tmp:
            path, out = Path(tmp) / "s.pdf", Path(tmp) / "cache"
            make_pdf(path, ["one", "two"])
            cancel = Event()
            extract = ds._pdf_page_specs
            def stop_after_page(*args):
                result = extract(*args)
                cancel.set()
                return result
            with patch.object(ds, "_pdf_page_specs", side_effect=stop_after_page):
                with self.assertRaises(ds.DecompositionCancelled):
                    ds.decompose(path, out_dir=out, cancel_event=cancel)
            self.assertEqual(list(out.glob("manifest-*.json")), [])
            resumed = ds.decompose(path, out_dir=out)
            self.assertEqual(resumed["resume"], dict(reusedUnits=1, computedUnits=1))

    def test_pdf_pages_keep_uncertainty(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "s.pdf"
            make_pdf(path, ["Reset blocks write", None])
            m = ds.decompose(path, expected_units=3)
            paragraphs = kinds(m, "PARAGRAPH")
            self.assertEqual(paragraphs[0]["text"], "Reset blocks write")
            self.assertEqual(paragraphs[0]["quality"], "TEXT_LAYER_ORDER_UNVERIFIED")
            self.assertEqual(paragraphs[0]["locator"]["page"], 1)
            reasons = sorted((e["locator"]["page"], e["reason"]) for e in kinds(m, "UNKNOWN_REGION"))
            self.assertEqual(reasons, [(1, "VECTOR_DRAWING_NOT_ENUMERATED"), (2, "NO_TEXT_LAYER"),
                                       (2, "VECTOR_DRAWING_NOT_ENUMERATED"), (3, "EXPECTED_PAGE_MISSING")])
            self.assertEqual([d["code"] for d in m["diagnostics"]], ["EXPECTED_UNIT_MISMATCH"])
            self.assertEqual(m["summary"]["decomposition"], "COMPLETE_WITH_UNPARSED")
            self.assertEqual(ds.elements_at(m, page=2).__len__(), 2)


def custom_docx(path, body, parts=None, rels=""):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f'<w:document {W_NS}><w:body>{body}</w:body></w:document>')
        z.writestr("word/_rels/document.xml.rels",
                   f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{rels}</Relationships>')
        for name, content in (parts or {}).items():
            z.writestr(name, content)


def p(text):
    return f'<w:p><w:r><w:t>{text}</w:t></w:r></w:p>'


class DocxExtendedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.path = Path(self.tmp.name) / "x.docx"

    def tearDown(self):
        self.tmp.cleanup()

    def test_comments_endnotes_headers_hyperlinks_and_notes_are_identified(self):
        body = ('<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Top</w:t></w:r></w:p>'
                '<w:p><w:r><w:t>Body</w:t></w:r><w:r><w:commentReference w:id="7"/></w:r>'
                '<w:r><w:endnoteReference w:id="3"/></w:r>'
                '<w:hyperlink r:id="rId9"><w:r><w:t>site</w:t></w:r></w:hyperlink>'
                '<w:fldSimple w:instr=" REF Bm1 \\h "><w:r><w:t>x</w:t></w:r></w:fldSimple></w:p>'
                + p("Note: check timing")
                + '<w:p/>')
        parts = {
            "word/comments.xml": f'<w:comments {W_NS}><w:comment w:id="7" w:author="rev" w:date="2026-01-01">'
                                 '<w:p><w:r><w:t>why?</w:t></w:r></w:p></w:comment></w:comments>',
            "word/endnotes.xml": f'<w:endnotes {W_NS}><w:endnote w:id="3"><w:p><w:r><w:t>end text</w:t></w:r></w:p>'
                                 '</w:endnote></w:endnotes>',
            "word/header1.xml": f'<w:hdr {W_NS}>{p("Header text")}</w:hdr>',
            "word/footer1.xml": f'<w:ftr {W_NS}>{p("Footer text")}</w:ftr>',
        }
        custom_docx(self.path, body, parts,
                    '<Relationship Id="rId9" Target="https://example.invalid/" TargetMode="External"/>')
        m = ds.decompose(self.path)
        notes = {e.get("noteKind"): e for e in kinds(m, "NOTE")}
        self.assertEqual(notes["comment"]["text"], "why?")
        self.assertEqual(notes["comment"]["author"], "rev")
        self.assertEqual(notes["body"]["text"], "Note: check timing")
        self.assertEqual(notes["body"]["targetCandidates"], [kinds(m, "PARAGRAPH")[0]["localId"]])
        self.assertEqual(kinds(m, "FOOTNOTE")[0]["noteKind"], "endnote")
        refs = {r["refKind"]: r for r in kinds(m, "REFERENCE")}
        self.assertEqual(refs["comment"]["targetCandidates"], [notes["comment"]["localId"]])
        self.assertEqual(refs["endnote"]["targetCandidates"], [kinds(m, "FOOTNOTE")[0]["localId"]])
        self.assertEqual((refs["hyperlink"]["target"], refs["hyperlink"]["targetMode"]), ("https://example.invalid/", "External"))
        self.assertIn("EXTERNAL_RELATIONSHIP_NOT_FETCHED", refs["hyperlink"]["diagnostics"])
        self.assertEqual(refs["field-ref"]["target"], "Bm1")
        self.assertEqual(sorted(e["text"] for e in kinds(m, "HEADER_FOOTER")), ["Footer text", "Header text"])
        self.assertEqual(kinds(m, "UNKNOWN_REGION"), [])
        self.assertEqual(m["coverage"]["missingUnits"], [])
        self.assertEqual(m["coverage"]["outOfRangeUnits"], [])
        self.assertEqual(m["coverage"]["duplicateLeafElements"], [])
        self.assertEqual(m["blankUnits"], ["body/p[4]"])

    def test_tracked_change_view_is_selectable_and_recorded(self):
        body = ('<w:p><w:r><w:t>keep</w:t></w:r><w:ins><w:r><w:t> new</w:t></w:r></w:ins>'
                '<w:del><w:r><w:delText> old</w:delText></w:r></w:del></w:p>')
        custom_docx(self.path, body)
        final = ds.decompose(self.path)
        original = ds.decompose(self.path, tracked_view="ORIGINAL")
        self.assertEqual(kinds(final, "PARAGRAPH")[0]["text"], "keep new")
        self.assertEqual(kinds(original, "PARAGRAPH")[0]["text"], "keep old")
        self.assertEqual(final["trackedChangeView"], "INSERTIONS_INCLUDED_DELETIONS_EXCLUDED")
        self.assertEqual(original["trackedChangeView"], "DELETIONS_INCLUDED_INSERTIONS_EXCLUDED")
        self.assertEqual(kinds(original, "PARAGRAPH")[0]["trackedChanges"]["textView"],
                         "DELETIONS_INCLUDED_INSERTIONS_EXCLUDED")
        self.assertEqual(kinds(original, "PARAGRAPH")[0]["trackedChanges"]["inserted"], [" new"])
        bad = ds.decompose(self.path, tracked_view="BOTH")
        self.assertEqual(kinds(bad, "UNKNOWN_REGION")[0]["reason"], "PARSE_FAILED:ValueError")

    def test_table_rows_get_column_headers_and_row_footnotes_and_image_hash(self):
        import hashlib
        body = ('<w:tbl><w:tr><w:trPr><w:tblHeader/></w:trPr><w:tc><w:p><w:r><w:t>Full</w:t></w:r></w:p></w:tc>'
                '<w:tc><w:p><w:r><w:t>Accept</w:t></w:r></w:p></w:tc></w:tr>'
                '<w:tr><w:tc><w:p><w:r><w:t>X</w:t></w:r><w:r><w:footnoteReference w:id="1"/></w:r></w:p></w:tc>'
                '<w:tc><w:p/></w:tc></w:tr></w:tbl>'
                '<w:p><w:r><w:drawing><a:blip r:embed="rId1"/></w:drawing></w:r></w:p>')
        parts = {"word/footnotes.xml": f'<w:footnotes {W_NS}><w:footnote w:id="1"><w:p><w:r><w:t>X is don\'t care</w:t></w:r>'
                                       '</w:p></w:footnote></w:footnotes>',
                 "word/media/image1.png": "PNGDATA"}
        custom_docx(self.path, body, parts, '<Relationship Id="rId1" Target="media/image1.png"/>')
        m = ds.decompose(self.path)
        rows = kinds(m, "TABLE_ROW")
        head_ids = [c["localId"] for c in kinds(m, "TABLE_CELL") if c["row"] == 0]
        foot = kinds(m, "FOOTNOTE")[0]["localId"]
        self.assertEqual(rows[1]["contextRefs"], [kinds(m, "TABLE")[0]["localId"]] + head_ids + [foot])
        self.assertTrue([c for c in kinds(m, "TABLE_CELL") if c["row"] == 1][1]["isEmpty"])
        self.assertEqual(kinds(m, "FIGURE")[0]["imageHash"], hashlib.sha256(b"PNGDATA").hexdigest())

    def test_resource_limits_become_explicit_unparsed_regions(self):
        nested = '<w:tbl><w:tr><w:tc><w:tbl><w:tr><w:tc><w:tbl><w:tr><w:tc><w:p/></w:tc></w:tr></w:tbl></w:tc></w:tr></w:tbl></w:tc></w:tr></w:tbl>'
        custom_docx(self.path, nested)
        old = ds.MAX_NEST
        ds.MAX_NEST = 2
        try:
            m = ds.decompose(self.path)
        finally:
            ds.MAX_NEST = old
        self.assertEqual([e["reason"] for e in kinds(m, "UNKNOWN_REGION")], ["NESTING_LIMIT_EXCEEDED"])
        self.assertEqual(len(kinds(m, "TABLE")), 2)
        grid = "<w:tbl><w:tr>" + "<w:tc><w:p/></w:tc>" * 5 + "</w:tr></w:tbl>"
        custom_docx(self.path, grid)
        old = ds.MAX_TABLE_CELLS
        ds.MAX_TABLE_CELLS = 3
        try:
            m = ds.decompose(self.path)
        finally:
            ds.MAX_TABLE_CELLS = old
        self.assertEqual(len(kinds(m, "TABLE_CELL")), 3)
        self.assertEqual([e["reason"] for e in kinds(m, "UNKNOWN_REGION")], ["TABLE_TOO_LARGE"])
        custom_docx(self.path, p("a") + p("b") + p("c"))
        old = ds.MAX_ELEMENTS
        ds.MAX_ELEMENTS = 2
        try:
            m = ds.decompose(self.path)
        finally:
            ds.MAX_ELEMENTS = old
        self.assertEqual((m["status"], kinds(m, "UNKNOWN_REGION")[0]["reason"]), ("FAILED", "PARSE_FAILED:ValueError"))

    def test_coverage_check_detects_missing_out_of_range_and_duplicates(self):
        custom_docx(self.path, p("a") + p("b"))
        m = ds.decompose(self.path)
        self.assertEqual(m["coverage"]["missingUnits"], [])
        broken = json.loads(json.dumps(m))
        broken["elements"] = [e for e in broken["elements"] if e["locator"].get("path") != "body/p[2]"]
        self.assertEqual(ds.check_coverage(broken)["missingUnits"], ["body/p[2]"])
        extra = json.loads(json.dumps(m))
        clone = dict(extra["elements"][1], localId="E-999999")
        stray = dict(clone, localId="E-999998", locator=dict(clone["locator"], path="body/p[9]"))
        extra["elements"] += [clone, stray]
        cov = ds.check_coverage(extra)
        self.assertEqual(cov["duplicateLeafElements"], ["E-999999"])
        self.assertEqual(cov["outOfRangeUnits"], ["body/p[9]"])


class MarkdownExtendedTests(unittest.TestCase):
    def test_expected_unit_limit_is_checked_before_opening_source(self):
        for invalid in (-1, True, ds.MAX_UNITS + 1, 1.5):
            with self.assertRaises(ValueError):
                ds.decompose("nonexistent.pdf", expected_units=invalid)

    def test_pipe_cells_preserve_inline_code_and_escaped_separators(self):
        line = r" | `a|b` | c\|d | ``x`|y`` | tail | "
        cells = ds._split_cells(line, 10)
        self.assertEqual([c[0] for c in cells], [r"`a|b`", r"c\|d", "``x`|y``", "tail"])
        for text, start, end in cells:
            self.assertEqual(line[start - 10:end - 10], text)

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def decompose(self, text):
        path = self.dir / "s.md"
        path.write_text(text, encoding="utf-8", newline="\n")
        return ds.decompose(path)

    def test_diagram_notes_captions_and_caption_references(self):
        (self.dir / "wave.png").write_bytes(b"IMG")
        m = self.decompose(
            "# S\n\nTable 4-1 Accept\n\n| A | B |\n|---|---|\n| 1 | 0 |\n\nNote: X is don't care\n\n"
            "![wave](wave.png)\n\nFigure 2 Waveform\n\nSee Table 4-1 and Figure 2 and Figure 9.\n\n"
            "```wavedrom\n{signal: []}\n```\n\n```mermaid\nstateDiagram-v2\n  [*] --> Idle\n```\n\n"
            "```mermaid\ngraph TD\n```\n\n> [!NOTE]\n> alert\n")
        table, figure = kinds(m, "TABLE")[0], kinds(m, "FIGURE")[0]
        self.assertEqual(table["caption"], "Table 4-1 Accept")
        self.assertEqual(figure["caption"], "Figure 2 Waveform")
        self.assertEqual(len(kinds(m, "TIMING_DIAGRAM")), 1)
        self.assertEqual(len(kinds(m, "FSM_DIAGRAM")), 1)
        self.assertEqual(len(kinds(m, "CODE_BLOCK")), 1)
        notes = kinds(m, "NOTE")
        self.assertEqual(len(notes), 2)
        self.assertEqual(notes[0]["targetCandidates"], [table["localId"]])
        refs = [r for r in kinds(m, "REFERENCE") if r["refKind"] == "caption"]
        self.assertEqual([(r["target"], r["targetCandidates"]) for r in refs],
                         [("table 4-1", [table["localId"]]), ("figure 2", [figure["localId"]])])
        self.assertEqual([d["label"] for d in m["diagnostics"] if d["code"] == "UNRESOLVED_CAPTION_REFERENCE"],
                         ["figure 9"])
        import hashlib
        self.assertEqual(figure["imageHash"], hashlib.sha256(b"IMG").hexdigest())
        self.assertEqual(m["coverage"]["uncoveredLines"], [])
        self.assertEqual(m["coverage"]["multiplyCoveredLines"], [])

    def test_image_hash_never_reads_remote_or_out_of_tree_targets(self):
        (self.dir.parent / "outside.png").write_bytes(b"x")
        m = self.decompose("![a](https://example.invalid/a.png)\n\n![b](../outside.png)\n\n![c](missing.png)\n")
        diags = [f["diagnostics"] for f in kinds(m, "FIGURE")]
        self.assertEqual([f.get("imageHash") for f in kinds(m, "FIGURE")], [None, None, None])
        self.assertIn("EXTERNAL_RELATIONSHIP_NOT_FETCHED", diags[0])
        self.assertIn("IMAGE_FILE_NOT_AVAILABLE", diags[1])
        self.assertIn("IMAGE_FILE_NOT_AVAILABLE", diags[2])
        (self.dir / "big.png").write_bytes(b"12345")
        old = ds.MAX_IMAGE_BYTES
        ds.MAX_IMAGE_BYTES = 2
        try:
            big = self.decompose("![d](big.png)\n")
        finally:
            ds.MAX_IMAGE_BYTES = old
        self.assertIn("IMAGE_TOO_LARGE_NOT_HASHED", kinds(big, "FIGURE")[0]["diagnostics"])

    def test_every_element_maps_back_to_its_source_line(self):
        m = self.decompose(MD)
        for e in m["elements"]:
            loc = e["locator"]
            if e["kind"] != "DOCUMENT" and "startLine" in loc:
                for line in (loc["startLine"], loc["endLine"]):
                    self.assertIn(e["localId"], ds.elements_at(m, line=line))
        text = MD
        for e in m["elements"]:
            if e["kind"] == "FOOTNOTE":
                self.assertEqual(text[e["locator"]["startChar"]:e["locator"]["endChar"]], e["text"])


class PdfExtendedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.path = Path(self.tmp.name) / "s.pdf"

    def tearDown(self):
        self.tmp.cleanup()

    def run_pdf(self, pages, **kw):
        make_pdf(self.path, pages)
        return ds.decompose(self.path, **kw)

    @staticmethod
    def tj(x, y, text, extra=""):
        return f"BT /F1 12 Tf {extra} {x} {y} Td ({text}) Tj ET "

    def codes(self, m):
        return sorted(d["code"] for d in m["diagnostics"])

    def test_two_column_page_keeps_candidates_and_never_claims_order(self):
        stream = (self.tj(10, 180, "Left one") + self.tj(120, 180, "Right one")
                  + self.tj(10, 160, "Left two") + self.tj(120, 160, "Right two"))
        m = self.run_pdf([dict(stream=stream)])
        self.assertEqual(self.codes(m), ["MULTI_COLUMN_SUSPECTED"])
        para = kinds(m, "PARAGRAPH")[0]
        self.assertEqual(para["quality"], "TEXT_LAYER_ORDER_UNVERIFIED")
        self.assertIn("MULTI_COLUMN_SUSPECTED", para["diagnostics"])
        self.assertIn("READING_ORDER_UNVERIFIED", para["diagnostics"])
        self.assertEqual(m["diagnostics"][0]["columnX"], [10, 120])
        self.assertEqual(m["summary"]["decomposition"], "COMPLETE_WITH_UNPARSED")

    def test_garbled_text_layer_becomes_unparsed_with_original_text_kept(self):
        m = self.run_pdf([dict(stream="BT /F1 12 Tf 20 100 Td (\\001\\002\\003\\004\\005\\006) Tj ET")])
        reasons = [e["reason"] for e in kinds(m, "UNKNOWN_REGION")]
        self.assertIn("TEXT_LAYER_GARBLED", reasons)
        self.assertEqual(kinds(m, "PARAGRAPH"), [])
        self.assertTrue(kinds(m, "UNKNOWN_REGION")[0]["text"])

    def test_image_only_page_is_not_text_missing_and_vectors_stay_unparsed(self):
        m = self.run_pdf([dict(stream="q 100 0 0 50 20 20 cm /Im1 Do Q", image=True)])
        figure = kinds(m, "FIGURE")[0]
        self.assertEqual(len(figure["imageHash"]), 64)
        self.assertEqual(figure["locator"]["bbox"], [20.0, 130.0, 120.0, 180.0])
        self.assertEqual(figure["locator"]["bboxUserSpace"] if "bboxUserSpace" in figure["locator"]
                         else figure["bboxUserSpace"], [20.0, 20.0, 120.0, 70.0])
        self.assertEqual(kinds(m, "PARAGRAPH"), [])
        self.assertEqual([e["reason"] for e in kinds(m, "UNKNOWN_REGION")], ["VECTOR_DRAWING_NOT_ENUMERATED"])
        old = ds.MAX_IMAGE_BYTES
        ds.MAX_IMAGE_BYTES = 0
        try:
            big = self.run_pdf([dict(stream="q 100 0 0 50 20 20 cm /Im1 Do Q", image=True)])
        finally:
            ds.MAX_IMAGE_BYTES = old
        self.assertIsNone(kinds(big, "FIGURE")[0].get("imageHash"))
        self.assertIn("IMAGE_TOO_LARGE_NOT_HASHED", kinds(big, "FIGURE")[0]["diagnostics"])

    def test_text_over_figure_is_flagged_on_both(self):
        stream = "q 100 0 0 100 20 60 cm /Im1 Do Q " + self.tj(40, 100, "caption inside")
        m = self.run_pdf([dict(stream=stream, image=True)])
        self.assertEqual(self.codes(m), ["TEXT_OVERLAPS_FIGURE"])
        self.assertIn("TEXT_OVERLAPS_FIGURE", kinds(m, "FIGURE")[0]["diagnostics"])
        self.assertIn("TEXT_OVERLAPS_FIGURE", kinds(m, "PARAGRAPH")[0]["diagnostics"])
        apart = self.run_pdf([dict(stream="q 50 0 0 50 20 20 cm /Im1 Do Q " + self.tj(20, 150, "far away"),
                                   image=True)])
        self.assertEqual(self.codes(apart), [])

    def test_invisible_text_is_flagged_not_trusted(self):
        m = self.run_pdf([dict(stream=self.tj(20, 100, "hidden words", "3 Tr"))])
        self.assertEqual(self.codes(m), ["INVISIBLE_TEXT_PRESENT"])
        self.assertIn("INVISIBLE_TEXT_PRESENT", kinds(m, "PARAGRAPH")[0]["diagnostics"])
        visible = self.run_pdf([dict(stream=self.tj(20, 100, "shown words", "0 Tr"))])
        self.assertEqual(self.codes(visible), [])

    def test_borderless_table_is_not_treated_as_paragraph_success(self):
        stream = "".join(self.tj(x, y, f"c{x}{y}") for y in (180, 160, 140) for x in (20, 80, 140))
        m = self.run_pdf([dict(stream=stream)])
        self.assertEqual(self.codes(m), ["BORDERLESS_TABLE_SUSPECTED"])
        reasons = [e["reason"] for e in kinds(m, "UNKNOWN_REGION")]
        self.assertIn("BORDERLESS_TABLE_SUSPECTED", reasons)
        self.assertEqual(kinds(m, "TABLE"), [])

    def test_rotated_page_with_text_records_transform_and_maps_annotation_box(self):
        m = self.run_pdf([dict(stream=self.tj(20, 100, "rotated text"), rotate=90, link="[20 100 60 120]")])
        para = kinds(m, "PARAGRAPH")[0]
        self.assertEqual(para["pageInfo"]["rotation"], 90)
        self.assertEqual(para["locator"]["rotation"], 90)
        self.assertEqual(para["locator"]["userToDisplay"], [0, 1, 1, 0, 0.0, 0.0])
        self.assertEqual(para["pageInfo"]["textOriginBounds"], [100.0, 20.0, 100.0, 20.0])
        link = kinds(m, "REFERENCE")[0]
        self.assertEqual(link["locator"]["bbox"], [100.0, 20.0, 120.0, 60.0])
        for rotate, matrix in ((0, [1, 0, 0, -1, 0.0, 200.0]), (180, [-1, 0, 0, 1, 200.0, 0.0]),
                               (270, [0, -1, -1, 0, 200.0, 200.0])):
            r = self.run_pdf([dict(stream=self.tj(20, 100, "t"), rotate=rotate)])
            self.assertEqual(kinds(r, "PARAGRAPH")[0]["locator"]["userToDisplay"], matrix)

    def test_page_extraction_failure_is_kept_not_blanked(self):
        from unittest import mock
        from pypdf import PageObject
        make_pdf(self.path, ["one", "two"])
        original = PageObject.extract_text
        calls = []

        def flaky(page, *a, **k):
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("boom")
            return original(page, *a, **k)

        with mock.patch.object(PageObject, "extract_text", flaky):
            m = ds.decompose(self.path)
        failed = [e for e in kinds(m, "UNKNOWN_REGION") if e["reason"] == "PAGE_EXTRACTION_FAILED"]
        self.assertEqual([(e["locator"]["page"], e["errorType"]) for e in failed], [(1, "RuntimeError")])
        self.assertEqual([e["text"] for e in kinds(m, "PARAGRAPH")], ["two"])
        self.assertIn("PAGE_EXTRACTION_FAILED", self.codes(m))
        self.assertEqual(m["coverage"]["missingUnits"], [])

    def test_expected_page_set_detects_out_of_range_pages(self):
        m = self.run_pdf(["a", "b", "c"], expected_units=2)
        self.assertEqual(m["coverage"]["outOfRangeUnits"], [3])
        self.assertEqual(m["coverage"]["missingUnits"], [])

    def test_confirmed_pages_are_reused_only_for_same_source_and_settings(self):
        out = Path(self.tmp.name) / "units"
        pages = [f"page {n}" for n in range(1, 6)]
        make_pdf(self.path, pages)
        first = ds.decompose(self.path, out_dir=out)
        self.assertEqual(first["resume"], dict(reusedUnits=0, computedUnits=5))
        second = ds.decompose(self.path, out_dir=out)
        self.assertEqual(second["resume"], dict(reusedUnits=5, computedUnits=0))
        unit_dir = next(d for d in out.iterdir() if d.is_dir())
        (unit_dir / "page-000002.json").unlink()
        (unit_dir / "page-000004.json").write_text("{corrupt", encoding="utf-8")
        third = ds.decompose(self.path, out_dir=out)
        self.assertEqual(third["resume"], dict(reusedUnits=3, computedUnits=2))
        self.assertEqual(json.dumps(first["elements"], sort_keys=True), json.dumps(third["elements"], sort_keys=True))
        self.assertEqual([f for f in unit_dir.iterdir() if f.suffix == ".tmp"], [])
        self.assertTrue(list(out.glob("manifest-*.json")))
        other = ds.decompose(self.path, out_dir=out, expected_units=6)
        self.assertEqual(other["resume"]["reusedUnits"], 0)
        make_pdf(self.path, pages[:4] + ["changed"])
        changed = ds.decompose(self.path, out_dir=out)
        self.assertEqual(changed["resume"]["reusedUnits"], 0)
        self.assertEqual(kinds(changed, "PARAGRAPH")[-1]["text"], "changed")

    def test_element_to_source_and_source_to_element_agree_for_pages(self):
        m = self.run_pdf(["first", "second"])
        for e in m["elements"]:
            page = e["locator"].get("page")
            if e["kind"] != "DOCUMENT" and page:
                self.assertIn(e["localId"], ds.elements_at(m, page=page))
        self.assertEqual(sorted(e["text"] for e in kinds(m, "PARAGRAPH") if e["localId"] in ds.elements_at(m, page=2)),
                         ["second"])

    def test_table_continuation_is_a_candidate_and_ambiguity_is_not_merged(self):
        def table(i, page, cols):
            return dict(localId=f"E-{i}", kind="TABLE", parentLocalId=None, order=i, columnCount=cols,
                        locator=dict(kind="pdf", page=page))
        m = dict(elements=[table(1, 1, 3), table(2, 2, 3), table(3, 5, 3), table(4, 6, 3), table(5, 6, 3),
                           table(6, 8, 2), table(7, 9, 3)])
        ds.link_table_continuations(m)
        by = {e["localId"]: e for e in m["elements"]}
        self.assertEqual((by["E-1"]["continuationStatus"], by["E-1"]["continuationCandidates"]), ("CANDIDATE", ["E-2"]))
        self.assertEqual(by["E-3"]["continuationStatus"], "AMBIGUOUS_NOT_MERGED")
        self.assertEqual(by["E-3"]["continuationCandidates"], ["E-4", "E-5"])
        self.assertNotIn("continuationStatus", by["E-6"])


class BenchmarkTests(unittest.TestCase):
    def test_benchmark_row_has_the_measured_fields_on_a_small_fixture(self):
        sys.path.insert(0, str(ROOT / "tests"))
        import benchmark_document_structure as bench
        row = bench.run(12)
        self.assertEqual(row["pages"], 12)
        self.assertEqual(row["coldResume"], dict(reusedUnits=0, computedUnits=12))
        self.assertEqual(row["warmResume"], dict(reusedUnits=12, computedUnits=0))
        self.assertEqual(row["partialResume"]["reusedUnits"] + row["partialResume"]["computedUnits"], 12)
        self.assertTrue(row["deterministicAfterResume"])
        self.assertEqual(row["missingUnits"], 0)
        self.assertGreater(row["peakRssBytes"], 0)
        self.assertEqual(len(row["fixtureSha256"]), 64)


if __name__ == "__main__":
    unittest.main()
