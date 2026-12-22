from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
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


def make_pdf(path, pages):
    """pages: list of text or None (blank). Minimal hand-built PDF."""
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", None, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text in pages:
        page_no = len(objs) + 1
        kids.append(f"{page_no} 0 R")
        if text is None:
            objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Rotate 90 >>")
        else:
            stream = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode()
            objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Resources << /Font << /F1 3 0 R >> >> "
                        f"/Contents {page_no + 1} 0 R >>".encode())
            objs.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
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


if __name__ == "__main__":
    unittest.main()
