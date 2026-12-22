"""SEC-002 candidate: mechanical, AI-free decomposition of a source document into a structure manifest.

Nothing here interprets meaning. Anything that cannot be decomposed is kept as UNKNOWN_REGION.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import zipfile

from document_source import MAX_DOCUMENT, MAX_TEXT, MAX_UNITS

PARSER_VERSION = "candidate-1"
MAX_ELEMENTS = 500000
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PKG_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
CAPABILITIES = {
    "markdown": ["structure", "tables", "code-fences", "footnotes", "references", "equations-dollar"],
    "docx": ["structure", "tables", "nested-tables", "merged-cells", "footnotes", "images",
             "equations-omml", "tracked-changes-detection", "headers-footers"],
    "pdf": ["page-enumeration", "text-layer", "embedded-images", "annotations"],
}
LEAF_BLOCKS = {"SECTION", "PARAGRAPH", "LIST_ITEM", "TABLE", "CODE_BLOCK", "FIGURE", "EQUATION",
               "FOOTNOTE", "UNKNOWN_REGION", "NOTE", "HEADER_FOOTER"}


class StaleSource(ValueError):
    pass


class Builder:
    def __init__(self):
        self.elements = []
        self.diagnostics = []

    def add(self, kind, parent, locator, text=None, quality="EXACT_TEXT", **extra):
        if len(self.elements) >= MAX_ELEMENTS:
            raise ValueError("Element limit exceeded")
        element = dict(localId=f"E-{len(self.elements) + 1:06d}", kind=kind, parentLocalId=parent,
                       order=len(self.elements) + 1, locator=locator)
        if text is not None:
            element["text"] = text
            element["normalizedText"], element["normalizationMap"] = normalize(text)
        if quality:
            element["quality"] = quality
        element.update({k: v for k, v in extra.items() if v is not None})
        self.elements.append(element)
        return element

    def unknown(self, parent, locator, reason, needs, text=None):
        return self.add("UNKNOWN_REGION", parent, locator, text, quality="UNPARSED",
                        reason=reason, requiredCapability=needs)


def normalize(text):
    """Whitespace-collapsed text plus [normStart, rawStart, length] runs mapping back to the raw text."""
    pieces, runs, out = [], [], 0
    for match in re.finditer(r"\S+", text):
        if pieces:
            out += 1
        runs.append([out, match.start(), match.end() - match.start()])
        pieces.append(match.group())
        out += match.end() - match.start()
    normalized = " ".join(pieces)
    return normalized, (None if normalized == text else runs)


# ---------------------------------------------------------------- Markdown

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})\s*([^\s`]*)")
HEADING = re.compile(r"^ {0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
SEPARATOR = re.compile(r"^\s*\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)*\|?\s*$")
LIST = re.compile(r"^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$")
FOOTDEF = re.compile(r"^ {0,3}\[\^([^\]\s]+)\]:\s?(.*)$")
IMAGE = re.compile(r"^\s*!\[([^\]]*)\]\(([^)]*)\)\s*$")
HTML = re.compile(r"^\s*<[A-Za-z!/?]")
FOOTREF = re.compile(r"(?<!^)\[\^([^\]\s]+)\](?!:)")
LINK = re.compile(r"(?<!!)\[([^\]]*)\]\(([^)\s]+)[^)]*\)")


def _starts_block(line, next_line):
    return bool(FENCE.match(line) or HEADING.match(line) or LIST.match(line) or FOOTDEF.match(line)
                or HTML.match(line) or line.strip() == "$$" or IMAGE.match(line)
                or (_is_table_head(line, next_line)))


def _is_table_head(line, next_line):
    return "|" in line and next_line is not None and "|" in next_line and bool(SEPARATOR.match(next_line))


def _split_cells(line, base):
    """Cells of a pipe row as (text, startChar, endChar) with absolute offsets."""
    start = len(line) - len(line.lstrip())
    stop = len(line.rstrip())
    cells, begin, i = [], start, start
    if i < stop and line[i] == "|":
        begin = i + 1
        i += 1
    while i <= stop:
        if i == stop or (line[i] == "|" and line[i - 1] != "\\"):
            if not (i == stop and line[begin:i].strip() == "" and begin > start and line[stop - 1] == "|"):
                raw = line[begin:i]
                lead = len(raw) - len(raw.lstrip())
                cells.append((raw.strip(), base + begin + lead, base + begin + lead + len(raw.strip())))
            begin = i + 1
        i += 1
    return cells


def _markdown(b, text, diagnostics):
    lines = text.splitlines(keepends=True)
    offsets, pos = [], 0
    for line in lines:
        offsets.append(pos)
        pos += len(line)
    body = [line.rstrip("\r\n") for line in lines]

    def locator(first, last):
        return dict(kind="markdown", startLine=first + 1, endLine=last + 1, startChar=offsets[first],
                    endChar=offsets[last] + len(body[last]))

    root = b.add("DOCUMENT", None, dict(kind="markdown", startLine=1, endLine=max(len(lines), 1),
                                        startChar=0, endChar=len(text)), None, quality=None, format="markdown")
    stack = []  # (level, localId)
    footnotes, refs = {}, []
    tables_refs = {}

    def parent_section():
        return stack[-1][1] if stack else root["localId"]

    def refs_in(parent, line_index, line_text):
        base = offsets[line_index]
        for m in FOOTREF.finditer(line_text):
            e = b.add("REFERENCE", parent, dict(kind="markdown", startLine=line_index + 1, endLine=line_index + 1,
                      startChar=base + m.start(), endChar=base + m.end()), m.group(), refKind="footnote",
                      target=m.group(1))
            refs.append(e)
        for m in LINK.finditer(line_text):
            b.add("REFERENCE", parent, dict(kind="markdown", startLine=line_index + 1, endLine=line_index + 1,
                  startChar=base + m.start(), endChar=base + m.end()), m.group(), refKind="link", target=m.group(2))

    i, n = 0, len(body)
    while i < n:
        line = body[i]
        nxt = body[i + 1] if i + 1 < n else None
        if not line.strip():
            i += 1
            continue
        fence = FENCE.match(line)
        if fence:
            mark = fence.group(1)
            j = i + 1
            while j < n and not re.match(r"^ {0,3}" + re.escape(mark[0]) + "{%d,}\\s*$" % len(mark), body[j]):
                j += 1
            closed = j < n
            last = j if closed else n - 1
            e = b.add("CODE_BLOCK", parent_section(), locator(i, last), "\n".join(body[i:last + 1]),
                      language=fence.group(2) or None, bodyStartLine=i + 2, closed=closed)
            if not closed:
                diagnostics.append(dict(code="UNCLOSED_CODE_FENCE", element=e["localId"], line=i + 1))
            i = last + 1
            continue
        heading = HEADING.match(line)
        setext = (not heading and nxt is not None and re.match(r"^ {0,3}(=+|-+)\s*$", nxt)
                  and not LIST.match(line) and not _starts_block(line, nxt))
        if heading or setext:
            level = len(heading.group(1)) if heading else (1 if nxt.strip().startswith("=") else 2)
            while stack and stack[-1][0] >= level:
                stack.pop()
            e = b.add("SECTION", parent_section(), locator(i, i + (0 if heading else 1)),
                      heading.group(2) if heading else line.strip(), level=level)
            stack.append((level, e["localId"]))
            i += 1 if heading else 2
            continue
        if line.strip() == "$$":
            j = i + 1
            while j < n and body[j].strip() != "$$":
                j += 1
            last = min(j, n - 1)
            b.add("EQUATION", parent_section(), locator(i, last), "\n".join(body[i:last + 1]),
                  quality="ORIGINAL_NOTATION", notation="tex-dollar", closed=j < n)
            i = last + 1
            continue
        if _is_table_head(line, nxt):
            j = i + 2
            while j < n and body[j].strip() and "|" in body[j]:
                j += 1
            table = b.add("TABLE", parent_section(), locator(i, j - 1), "\n".join(body[i:j]),
                          columnCount=len(_split_cells(line, 0)))
            header_cells = _split_cells(line, offsets[i])
            header_ids = []
            for row_no, k in enumerate([i] + list(range(i + 2, j))):
                cells = _split_cells(body[k], offsets[k])
                row = b.add("TABLE_ROW", table["localId"], locator(k, k), body[k], rowIndex=row_no,
                            isHeader=(row_no == 0), cellCount=len(cells))
                row_refs = []
                for col, (ctext, s, e_) in enumerate(cells):
                    cell = b.add("TABLE_CELL", row["localId"], dict(kind="markdown", startLine=k + 1, endLine=k + 1,
                                 startChar=s, endChar=e_), ctext, row=row_no, column=col, rowSpan=1, colSpan=1,
                                 isEmpty=(ctext == ""),
                                 columnHeader=(header_cells[col][0] if col < len(header_cells) else None))
                    if row_no == 0:
                        header_ids.append(cell["localId"])
                    for m in FOOTREF.finditer(ctext):
                        ref = b.add("REFERENCE", cell["localId"], dict(kind="markdown", startLine=k + 1, endLine=k + 1,
                                    startChar=s + m.start(), endChar=s + m.end()), m.group(), refKind="footnote",
                                    target=m.group(1))
                        refs.append(ref)
                        row_refs.append(ref)
                if row_no:
                    row["contextRefs"] = [table["localId"]] + header_ids[:]
                    tables_refs[row["localId"]] = row_refs
            i = j
            continue
        foot = FOOTDEF.match(line)
        if foot:
            j = i + 1
            while j < n and body[j].strip() and re.match(r"^( {2,}|\t)", body[j]):
                j += 1
            e = b.add("FOOTNOTE", root["localId"], locator(i, j - 1), "\n".join(body[i:j]), label=foot.group(1))
            footnotes[foot.group(1)] = e
            i = j
            continue
        image = IMAGE.match(line)
        if image:
            b.add("FIGURE", parent_section(), locator(i, i), line.strip(), quality="VISUAL_ONLY", alt=image.group(1),
                  target=image.group(2), diagnostics=["SEMANTIC_ANALYSIS_PENDING"])
            i += 1
            continue
        if HTML.match(line):
            j = i
            while j + 1 < n and body[j + 1].strip():
                j += 1
            b.unknown(parent_section(), locator(i, j), "HTML_EMBEDDED_UNSUPPORTED", "markdown.html",
                      "\n".join(body[i:j + 1]))
            i = j + 1
            continue
        item = LIST.match(line)
        if item:
            j = i + 1
            while j < n and body[j].strip() and not _starts_block(body[j], body[j + 1] if j + 1 < n else None) \
                    and re.match(r"^\s+\S", body[j]):
                j += 1
            e = b.add("LIST_ITEM", parent_section(), locator(i, j - 1), "\n".join(body[i:j]),
                      marker=item.group(2), depth=len(item.group(1).replace("\t", "    ")) // 2)
            for k in range(i, j):
                refs_in(e["localId"], k, body[k])
            i = j
            continue
        j = i + 1
        while j < n and body[j].strip() and not _starts_block(body[j], body[j + 1] if j + 1 < n else None):
            j += 1
        e = b.add("PARAGRAPH", parent_section(), locator(i, j - 1), "\n".join(body[i:j]))
        for k in range(i, j):
            refs_in(e["localId"], k, body[k])
        i = j

    for ref in refs:
        if ref.get("refKind") == "footnote":
            target = footnotes.get(ref["target"])
            if target:
                ref["targetCandidates"] = [target["localId"]]
            else:
                diagnostics.append(dict(code="UNRESOLVED_FOOTNOTE_REFERENCE", element=ref["localId"],
                                        label=ref["target"]))
    by_id = {e["localId"]: e for e in b.elements}
    for row_id, row_refs in tables_refs.items():
        ids = [footnotes[r["target"]]["localId"] for r in row_refs if r["target"] in footnotes]
        by_id[row_id]["contextRefs"] += ids
    return root


# ---------------------------------------------------------------- DOCX

def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _docx_text(node):
    parts = []

    def walk(n):
        for child in n:
            if child.tag in (W + "txbxContent", W + "delText"):
                continue
            if child.tag == W + "t":
                parts.append(child.text or "")
            elif child.tag == W + "tab":
                parts.append("\t")
            elif child.tag in (W + "br", W + "cr"):
                parts.append("\n")
            elif child.tag != W + "p" or n is node:
                walk(child)
    walk(node)
    return "".join(parts)


def _read_xml(archive, name, diagnostics):
    try:
        info = archive.getinfo(name)
    except KeyError:
        return None
    if info.file_size > MAX_TEXT:
        raise ValueError(f"{name} exceeds limit")
    data = archive.read(info)
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ValueError("XML declarations with entities are forbidden")
    return ET.fromstring(data)


def _docx(b, data, diagnostics):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        root_xml = _read_xml(archive, "word/document.xml", diagnostics)
        if root_xml is None:
            raise ValueError("word/document.xml is missing")
        foot_xml = _read_xml(archive, "word/footnotes.xml", diagnostics)
        end_xml = _read_xml(archive, "word/endnotes.xml", diagnostics)
        rels_xml = _read_xml(archive, "word/_rels/document.xml.rels", diagnostics)
        hf = {n: _read_xml(archive, n, diagnostics) for n in names
              if re.fullmatch(r"word/(header|footer)\d*\.xml", n)}
    rels = {}
    if rels_xml is not None:
        for rel in rels_xml.iter(PKG_REL + "Relationship"):
            rels[rel.get("Id")] = (rel.get("Target"), rel.get("TargetMode") or "Internal")
    doc = b.add("DOCUMENT", None, dict(kind="docx", part="word/document.xml", path="/"), None, quality=None,
                format="docx", pageNumbers="NOT_AVAILABLE")
    body = root_xml.find(W + "body")
    sections, notes, note_refs = [], {}, []
    state = dict(last=None)

    def loc(path, part="word/document.xml"):
        return dict(kind="docx", part=part, path=path)

    def parent():
        return sections[-1][1] if sections else doc["localId"]

    def refs_of(node, owner, path):
        for ref in [n for n in node.iter() if n.tag in (W + "footnoteReference", W + "endnoteReference")]:
            e = b.add("REFERENCE", owner, loc(path), None, quality=None, refKind=_local(ref.tag).replace("Reference", ""),
                      target=ref.get(W + "id"))
            note_refs.append(e)

    def tracked(node, element):
        ins = ["".join(t.text or "" for t in x.iter(W + "t")) for x in node.iter(W + "ins")]
        dele = ["".join(t.text or "" for t in x.iter(W + "delText")) for x in node.iter(W + "del")]
        if ins or dele or node.find(".//" + W + "moveFrom") is not None or node.find(".//" + W + "moveTo") is not None:
            element["trackedChanges"] = dict(inserted=ins, deleted=dele,
                                             textView="INSERTIONS_INCLUDED_DELETIONS_EXCLUDED")
            element.setdefault("diagnostics", []).append("TRACKED_CHANGES_PRESENT")

    def paragraph(p, path, owner):
        style_node = p.find(f"{W}pPr/{W}pStyle")
        style = style_node.get(W + "val") if style_node is not None else ""
        text = _docx_text(p)
        has_math = p.find(".//" + M + "oMath") is not None
        has_drawing = any(True for _ in p.iter(W + "drawing")) or any(True for _ in p.iter(W + "pict"))
        has_textbox = any(True for _ in p.iter(W + "txbxContent"))
        produced = []
        heading = re.fullmatch(r"(?i)heading\s*(\d+)|title", style or "")
        if heading and text.strip():
            level = int(heading.group(1)) if heading.group(1) else 1
            while sections and sections[-1][0] >= level:
                sections.pop()
            e = b.add("SECTION", parent(), loc(path), text, level=level, style=style)
            sections.append((level, e["localId"]))
        elif p.find(f"{W}pPr/{W}numPr") is not None and text.strip():
            ilvl = p.find(f"{W}pPr/{W}numPr/{W}ilvl")
            e = b.add("LIST_ITEM", owner, loc(path), text, depth=int(ilvl.get(W + "val")) if ilvl is not None else 0,
                      style=style or None)
        elif text.strip():
            e = b.add("PARAGRAPH", owner, loc(path), text, style=style or None,
                      role="CAPTION" if style.lower() == "caption" else None)
        else:
            e = None
        if e:
            tracked(p, e)
            produced.append(e)
            refs_of(p, e["localId"], path)
        elif not (has_math or has_drawing or has_textbox):
            tracked_probe = {}
            tracked(p, tracked_probe)
            if tracked_probe:
                e = b.add("PARAGRAPH", owner, loc(path), "", **tracked_probe)
                produced.append(e)
        if has_math:
            math_text = "".join(t.text or "" for t in p.iter(M + "t"))
            produced.append(b.add("EQUATION", owner, loc(path), math_text, quality="STRUCTURE_AVAILABLE",
                                  notation="omml", ommlXml=ET.tostring(p.find(".//" + M + "oMath"), encoding="unicode")))
        if has_drawing:
            for blip in p.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}blip"):
                rid = blip.get(R + "embed") or blip.get(R + "link")
                target, mode = rels.get(rid, (None, None))
                produced.append(b.add("FIGURE", owner, loc(path), None, quality="VISUAL_ONLY", relationshipId=rid,
                                      target=target, targetMode=mode, diagnostics=["SEMANTIC_ANALYSIS_PENDING"] + (
                                          ["EXTERNAL_RELATIONSHIP_NOT_FETCHED"] if mode == "External" else [])))
            if not any(x["kind"] == "FIGURE" for x in produced):
                produced.append(b.unknown(owner, loc(path), "DRAWING_WITHOUT_IMAGE_RELATIONSHIP", "docx.drawing"))
        if has_textbox:
            produced.append(b.unknown(owner, loc(path), "TEXTBOX_UNSUPPORTED", "docx.textbox"))
        return produced

    def table(tbl, path, owner):
        t = b.add("TABLE", owner, loc(path), None, quality="EXACT_TEXT")
        if tbl.find(f"{W}tblPr/{W}tblCaption") is not None:
            t["caption"] = tbl.find(f"{W}tblPr/{W}tblCaption").get(W + "val")
        origins, rows = {}, tbl.findall(W + "tr")
        t["rowCount"] = len(rows)
        for r_no, tr in enumerate(rows):
            row = b.add("TABLE_ROW", t["localId"], loc(f"{path}/tr[{r_no + 1}]"), None, quality=None, rowIndex=r_no,
                        isHeader=tr.find(f"{W}trPr/{W}tblHeader") is not None)
            if r_no:
                row["contextRefs"] = [t["localId"]]
            col = 0
            for c_no, tc in enumerate(tr.findall(W + "tc")):
                span_node = tc.find(f"{W}tcPr/{W}gridSpan")
                span = int(span_node.get(W + "val")) if span_node is not None else 1
                vm = tc.find(f"{W}tcPr/{W}vMerge")
                if vm is not None and vm.get(W + "val") in (None, "continue"):
                    origin = origins.get(col)
                    if origin:
                        origin["rowSpan"] += 1
                    else:
                        diagnostics_.append(dict(code="VMERGE_CONTINUE_WITHOUT_ORIGIN", path=f"{path}/tr[{r_no + 1}]"))
                    col += span
                    continue
                cpath = f"{path}/tr[{r_no + 1}]/tc[{c_no + 1}]"
                ptexts = [_docx_text(p) for p in tc.findall(W + "p")]
                cell = b.add("TABLE_CELL", row["localId"], loc(cpath), "\n".join(ptexts), row=r_no, column=col,
                             colSpan=span, rowSpan=1, isEmpty=not any(x.strip() for x in ptexts))
                tracked(tc, cell)
                if vm is not None:
                    origins[col] = cell
                else:
                    origins.pop(col, None)
                refs_of(tc, cell["localId"], cpath)
                for k, nested in enumerate(tc.findall(W + "tbl")):
                    table(nested, f"{cpath}/tbl[{k + 1}]", cell["localId"])
                col += span
        return t

    diagnostics_ = b.diagnostics
    counters = {}
    for node in (body if body is not None else []):
        tag = _local(node.tag)
        counters[tag] = counters.get(tag, 0) + 1
        path = f"body/{tag}[{counters[tag]}]"
        if tag == "p":
            made = paragraph(node, path, parent())
            if made and made[0].get("role") == "CAPTION" and state["last"] is not None:
                state["last"].setdefault("contextRefs", []).append(made[0]["localId"])
            state["last"] = made[0] if made else state["last"]
            if made and made[0].get("role") == "CAPTION":
                state["last"] = None
        elif tag == "tbl":
            before_caption = state.get("caption")
            t = table(node, path, parent())
            if before_caption:
                t.setdefault("contextRefs", []).append(before_caption)
            state["last"] = t
        elif tag == "sectPr":
            continue
        else:
            b.unknown(parent(), loc(path), f"BODY_NODE_UNSUPPORTED:{tag}", "docx." + tag)
        state["caption"] = None
        if tag == "p" and b.elements and b.elements[-1].get("role") == "CAPTION":
            state["caption"] = b.elements[-1]["localId"]

    for label, xml_root, tag in (("footnote", foot_xml, "footnote"), ("endnote", end_xml, "endnote")):
        if xml_root is None:
            continue
        for note in xml_root.findall(W + tag):
            if note.get(W + "type") in ("separator", "continuationSeparator", "continuationNotice"):
                continue
            nid = note.get(W + "id")
            text = "\n".join(_docx_text(p) for p in note.findall(W + "p"))
            part = f"word/{label}s.xml"
            e = b.add("FOOTNOTE", doc["localId"], loc(f"{label}s/{label}[id={nid}]", part), text, label=nid, noteKind=label)
            notes[(label, nid)] = e
    for ref in note_refs:
        target = notes.get((ref["refKind"], ref["target"]))
        if target:
            ref["targetCandidates"] = [target["localId"]]
        else:
            diagnostics_.append(dict(code="UNRESOLVED_NOTE_REFERENCE", element=ref["localId"], label=ref["target"]))
    for name, xml_root in sorted(hf.items()):
        for k, p in enumerate(xml_root.findall(W + "p")):
            text = _docx_text(p)
            if text.strip():
                b.add("HEADER_FOOTER", doc["localId"], loc(f"p[{k + 1}]", name), text, partName=name)
    handled = {"word/document.xml", "word/footnotes.xml", "word/endnotes.xml", "word/_rels/document.xml.rels",
               "[Content_Types].xml"} | set(hf)
    for name in sorted(names):
        if name in handled or name.endswith("/") or name.startswith(("_rels/", "docProps/", "word/media/",
                                                                     "word/theme/")) or name.endswith(".rels"):
            continue
        b.unknown(doc["localId"], loc("/", name), "PART_NOT_DECOMPOSED", "docx.part:" + name)
    return doc


# ---------------------------------------------------------------- PDF

def _pdf(b, data, diagnostics, expected_units):
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        raise ValueError("Encrypted PDF is unsupported")
    count = len(reader.pages)
    if count > MAX_UNITS:
        raise ValueError("Too many pages")
    doc = b.add("DOCUMENT", None, dict(kind="pdf", page=None), None, quality=None, format="pdf", pageCount=count)
    if expected_units is not None and expected_units != count:
        diagnostics.append(dict(code="EXPECTED_UNIT_MISMATCH", expected=expected_units, actual=count))
    for number in range(count + 1, (expected_units or 0) + 1):
        b.unknown(doc["localId"], dict(kind="pdf", page=number, bbox=None), "EXPECTED_PAGE_MISSING", "pdf.page")
    for number, page in enumerate(reader.pages, 1):
        box = [float(x) for x in page.mediabox]
        base = dict(kind="pdf", page=number, coordinateSystem="page-top-left-pt")
        info = dict(rotation=int(page.get("/Rotate", 0) or 0) % 360, mediaBox=box)
        try:
            text = page.extract_text() or ""
            images = list(page.images)
            annots = [a.get_object() for a in (page.get("/Annots") or [])]
        except Exception as error:
            b.unknown(doc["localId"], dict(base, bbox=None), "PAGE_EXTRACTION_FAILED", "pdf.page",
                      None)["errorType"] = type(error).__name__
            continue
        stripped = text.strip()
        if stripped:
            bad = sum(1 for c in stripped if c == "�" or (ord(c) < 32 and c not in "\n\t\r"))
            if bad and bad / len(stripped) > 0.05:
                b.unknown(doc["localId"], dict(base, bbox=None), "TEXT_LAYER_GARBLED", "pdf.ocr", text)
            else:
                for block in re.split(r"\n\s*\n", stripped):
                    b.add("PARAGRAPH", doc["localId"], dict(base, bbox=None), block, quality="TEXT_LAYER_ORDER_UNVERIFIED",
                          pageInfo=info, diagnostics=["READING_ORDER_UNVERIFIED", "BBOX_UNAVAILABLE"])
        elif not images:
            b.unknown(doc["localId"], dict(base, bbox=None), "NO_TEXT_LAYER", "pdf.ocr")
        for k, image in enumerate(images):
            b.add("FIGURE", doc["localId"], dict(base, bbox=None, imageIndex=k), None, quality="VISUAL_ONLY",
                  imageName=image.name, imageHash=hashlib.sha256(image.data).hexdigest(),
                  diagnostics=["SEMANTIC_ANALYSIS_PENDING", "BBOX_UNAVAILABLE"])
        for annot in annots:
            uri = (annot.get("/A") or {}).get("/URI") if hasattr(annot.get("/A") or {}, "get") else None
            if annot.get("/Subtype") == "/Link":
                b.add("REFERENCE", doc["localId"], dict(base, bbox=[float(x) for x in annot.get("/Rect", [])] or None),
                      None, quality=None, refKind="link", target=str(uri) if uri else None)
            else:
                b.add("NOTE", doc["localId"], dict(base, bbox=[float(x) for x in annot.get("/Rect", [])] or None),
                      str(annot.get("/Contents") or ""), annotationType=str(annot.get("/Subtype")))
        b.unknown(doc["localId"], dict(base, bbox=box), "VECTOR_DRAWING_NOT_ENUMERATED", "pdf.vector-enumeration")
    return doc


# ---------------------------------------------------------------- manifest

def check_coverage(manifest, source_text=None):
    """Structural checks: unique ids, valid parents/contextRefs and (Markdown) line coverage by block elements."""
    elements = manifest["elements"]
    ids = [e["localId"] for e in elements]
    found = dict(duplicateIds=sorted({i for i in ids if ids.count(i) > 1}) if len(set(ids)) != len(ids) else [],
                 danglingReferences=[])
    known = set(ids)
    for e in elements:
        refs = ([e["parentLocalId"]] if e["parentLocalId"] else []) + e.get("contextRefs", []) \
            + e.get("targetCandidates", [])
        found["danglingReferences"] += [(e["localId"], r) for r in refs if r not in known]
    if source_text is not None and manifest["format"] == "markdown":
        lines = source_text.splitlines()
        covered = {}
        for e in elements:
            if e["kind"] in LEAF_BLOCKS:
                loc = e["locator"]
                for ln in range(loc["startLine"], loc["endLine"] + 1):
                    covered.setdefault(ln, []).append(e["localId"])
        found["uncoveredLines"] = [n for n, t in enumerate(lines, 1) if t.strip() and n not in covered]
        found["multiplyCoveredLines"] = [n for n, v in covered.items() if len(v) > 1]
    return found


def elements_at(manifest, line=None, page=None):
    """Source-to-element lookup (Markdown line or PDF page)."""
    out = []
    for e in manifest["elements"]:
        loc = e["locator"]
        if line is not None and loc.get("startLine") and loc["startLine"] <= line <= loc["endLine"]:
            out.append(e["localId"])
        if page is not None and loc.get("page") == page:
            out.append(e["localId"])
    return out


def decompose(path, *, document_id="DOC-001", revision_id="REV-001", expected_hash=None, expected_units=None):
    path = Path(path)
    fmt = path.suffix.lower().lstrip(".")
    fmt = "markdown" if fmt in ("md", "markdown") else fmt
    b = Builder()
    failure = None
    if path.stat().st_size > MAX_DOCUMENT:
        failure, data = "DOCUMENT_TOO_LARGE", b""
    else:
        data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if expected_hash is not None and digest != expected_hash:
        raise StaleSource("Source hash differs from the registered revision; decompose a new revision")
    status = "DECOMPOSED"
    source_text = None
    if failure is None:
        try:
            if fmt == "markdown":
                source_text = data.decode("utf-8")
                if len(data) > MAX_TEXT:
                    raise ValueError("Markdown exceeds limit")
                _markdown(b, source_text, b.diagnostics)
            elif fmt == "docx":
                _docx(b, data, b.diagnostics)
            elif fmt == "pdf":
                _pdf(b, data, b.diagnostics, expected_units)
            else:
                failure = "UNSUPPORTED_FORMAT"
        except Exception as error:
            failure = f"PARSE_FAILED:{type(error).__name__}"
            b.diagnostics.append(dict(code="PARSE_FAILED", errorType=type(error).__name__, message=str(error)[:200]))
    if failure:
        b.elements.clear()
        doc = b.add("DOCUMENT", None, dict(kind="document"), None, quality=None, format=fmt or None)
        b.unknown(doc["localId"], dict(kind="document"), failure, "format:" + (fmt or "unknown"))
        status = "FAILED"
    manifest = dict(documentId=document_id, revisionId=revision_id, parserVersion=PARSER_VERSION,
                    source=dict(name=path.name, hash=digest, format=fmt, size=len(data)),
                    format=fmt, capabilities=CAPABILITIES.get(fmt, []), status=status,
                    elements=b.elements, diagnostics=b.diagnostics)
    manifest["coverage"] = check_coverage(manifest, source_text)
    unknown = [e for e in b.elements if e["kind"] == "UNKNOWN_REGION"]
    counts = {}
    for e in b.elements:
        counts[e["kind"]] = counts.get(e["kind"], 0) + 1
    manifest["summary"] = dict(elementCounts=counts, unparsedRegions=len(unknown),
                               unparsedReasons=sorted({e["reason"] for e in unknown}),
                               decomposition="COMPLETE_WITH_UNPARSED" if unknown else status,
                               semanticAnalysis="NOT_PERFORMED")
    return manifest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source")
    parser.add_argument("--expected-hash")
    parser.add_argument("--expected-units", type=int)
    args = parser.parse_args()
    print(json.dumps(decompose(args.source, expected_hash=args.expected_hash,
                               expected_units=args.expected_units), ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
