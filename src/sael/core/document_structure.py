"""SEC-002 candidate: mechanical, AI-free decomposition of a source document into a structure manifest.

Nothing here interprets meaning. Anything that cannot be decomposed is kept as UNKNOWN_REGION.
"""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import zipfile

from document_source import MAX_DOCUMENT, MAX_TEXT, MAX_UNITS

PARSER_VERSION = "candidate-2"
MAX_ELEMENTS = 500000
MAX_IMAGE_BYTES = 64 * 1024 * 1024
MAX_NEST = 16
MAX_TABLE_CELLS = 200000
TRACKED_VIEWS = {"FINAL": "INSERTIONS_INCLUDED_DELETIONS_EXCLUDED",
                 "ORIGINAL": "DELETIONS_INCLUDED_INSERTIONS_EXCLUDED"}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PKG_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
CAPABILITIES = {
    "markdown": ["structure", "tables", "code-fences", "footnotes", "references", "equations-dollar"],
    "docx": ["structure", "tables", "nested-tables", "merged-cells", "footnotes", "endnotes", "images",
             "equations-omml", "tracked-changes-detection", "tracked-change-view-selection", "comments",
             "hyperlinks", "headers-footers"],
    "pdf": ["page-enumeration", "text-layer", "embedded-images", "annotations", "image-placement-bbox",
            "page-transform", "layout-suspicion"],
}
LEAF_BLOCKS = {"SECTION", "PARAGRAPH", "LIST_ITEM", "TABLE", "CODE_BLOCK", "FIGURE", "EQUATION",
               "FOOTNOTE", "UNKNOWN_REGION", "NOTE", "HEADER_FOOTER", "TIMING_DIAGRAM", "FSM_DIAGRAM"}


class StaleSource(ValueError):
    pass


class DecompositionCancelled(Exception):
    """Confirmed page cache remains available for a later resume."""


def _check_cancel(cancel_event):
    if cancel_event is not None and cancel_event.is_set():
        raise DecompositionCancelled("document decomposition cancelled")


class Builder:
    def __init__(self, cancel_event=None):
        self.cancel_event = cancel_event
        self.elements = []
        self.diagnostics = []
        self.expected = None  # PDF page numbers or DOCX body paths that must each own a result
        self.blank = []  # expected units that legitimately yield no element (empty paragraphs)

    def add(self, kind, parent, locator, text=None, quality="EXACT_TEXT", **extra):
        _check_cancel(self.cancel_event)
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
    runs = list(re.finditer(r"`+", line[start:stop]))
    following, nearest = {}, {}
    for run in reversed(runs):
        length = len(run.group())
        following[start + run.start()] = nearest.get(length)
        nearest[length] = start + run.end()
    separators, i = [], start
    while i < stop:
        if line[i] == "\\":
            i += 2
        elif line[i] == "`":
            end = i + 1
            while end < stop and line[end] == "`":
                end += 1
            i = following.get(i) or end
        else:
            if line[i] == "|":
                separators.append(i)
            i += 1
    begin = start + 1 if separators and separators[0] == start else start
    end = stop - 1 if separators and separators[-1] == stop - 1 else stop
    cells = []
    for boundary in [p for p in separators if begin <= p < end] + [end]:
        raw = line[begin:boundary]
        lead = len(raw) - len(raw.lstrip())
        cells.append((raw.strip(), base + begin + lead, base + begin + lead + len(raw.strip())))
        begin = boundary + 1
    return cells


CAPTION_TYPES = {"table": "table", "表": "table", "figure": "figure", "fig.": "figure", "図": "figure"}
INLINE_CAPTION = re.compile(r"(table|figure|fig\.|表|図)\s*(\d+(?:[-.]\d+)*)", re.IGNORECASE)
DIAGRAM_FENCES = {"wavedrom": "TIMING_DIAGRAM", "timing": "TIMING_DIAGRAM"}


def _caption_key(text):
    m = CAPTION_RE.match(text)
    return (CAPTION_TYPES[m.group(1).lower()], m.group(2)) if m else None


def _image_hash(base_dir, target):
    """(sha256 or None, diagnostics) for a Markdown image target; remote and out-of-tree paths are never read."""
    if base_dir is None or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:|^//", target or ""):
        return None, ["EXTERNAL_RELATIONSHIP_NOT_FETCHED"] if target else []
    try:
        root = Path(base_dir).resolve()
        path = (root / target.split("#")[0].split("?")[0]).resolve()
        path.relative_to(root)
        if not path.is_file():
            return None, ["IMAGE_FILE_NOT_AVAILABLE"]
        if path.stat().st_size > MAX_IMAGE_BYTES:
            return None, ["IMAGE_TOO_LARGE_NOT_HASHED"]
        return hashlib.sha256(path.read_bytes()).hexdigest(), []
    except (OSError, ValueError):
        return None, ["IMAGE_FILE_NOT_AVAILABLE"]


def _source_lines(text):
    """Split on indexed LF/CRLF boundaries, retaining original characters."""
    return re.findall(r"[^\n]*\n|[^\n]+", text)


def _markdown(b, text, diagnostics, base_dir=None):
    lines = _source_lines(text)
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
        for m in INLINE_CAPTION.finditer(line_text):
            pending_captions.append((parent, dict(kind="markdown", startLine=line_index + 1, endLine=line_index + 1,
                                    startChar=base + m.start(), endChar=base + m.end()), m.group(),
                                    (CAPTION_TYPES[m.group(1).lower()], m.group(2))))

    labels, pending_captions, cur = {}, [], None

    def attach_caption(caption, target):
        key = _caption_key(caption["text"])
        wanted = "table" if target["kind"] == "TABLE" else "figure"
        if not key or key[0] != wanted:
            return
        caption["role"] = "CAPTION"
        target["caption"] = caption["text"]
        target.setdefault("contextRefs", []).append(caption["localId"])
        labels[key] = target["localId"]

    i, n = 0, len(body)
    while i < n:
        line = body[i]
        nxt = body[i + 1] if i + 1 < n else None
        if not line.strip():
            i += 1
            continue
        prev, cur = cur, None
        fence = FENCE.match(line)
        if fence:
            mark = fence.group(1)
            j = i + 1
            while j < n and not re.match(r"^ {0,3}" + re.escape(mark[0]) + "{%d,}\\s*$" % len(mark), body[j]):
                j += 1
            closed = j < n
            last_line = j if closed else n - 1
            language = fence.group(2) or None
            kind = DIAGRAM_FENCES.get((language or "").lower(), "CODE_BLOCK")
            if (language or "").lower() == "mermaid" and i + 1 < n and body[i + 1].strip().startswith("stateDiagram"):
                kind = "FSM_DIAGRAM"
            extra = dict(notation=language) if kind != "CODE_BLOCK" else {}
            if kind != "CODE_BLOCK":
                extra["diagnostics"] = ["SEMANTIC_ANALYSIS_PENDING"]
            e = b.add(kind, parent_section(), locator(i, last_line), "\n".join(body[i:last_line + 1]),
                      language=language, bodyStartLine=i + 2, closed=closed, **extra)
            if not closed:
                diagnostics.append(dict(code="UNCLOSED_CODE_FENCE", element=e["localId"], line=i + 1))
            i = last_line + 1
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
            if prev and prev[0]["kind"] == "PARAGRAPH" and i - prev[1] <= 2:
                attach_caption(prev[0], table)
            cur = (table, j - 1)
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
            digest, image_diag = _image_hash(base_dir, image.group(2))
            figure = b.add("FIGURE", parent_section(), locator(i, i), line.strip(), quality="VISUAL_ONLY",
                           alt=image.group(1), target=image.group(2), imageHash=digest,
                           diagnostics=["SEMANTIC_ANALYSIS_PENDING"] + image_diag)
            if prev and prev[0]["kind"] == "PARAGRAPH" and i - prev[1] <= 2:
                attach_caption(prev[0], figure)
            cur = (figure, i)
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
        para_text = "\n".join(body[i:j])
        is_note = bool(NOTE_RE.match(para_text))
        e = b.add("NOTE" if is_note else "PARAGRAPH", parent_section(), locator(i, j - 1), para_text,
                  **(dict(noteKind="body", targetCandidates=[prev[0]["localId"]]) if is_note and prev else
                     dict(noteKind="body") if is_note else {}))
        if prev and not is_note and prev[0]["kind"] in ("FIGURE", "TABLE") and "caption" not in prev[0] \
                and i - prev[1] <= 2:
            attach_caption(e, prev[0])
        for k in range(i, j):
            refs_in(e["localId"], k, body[k])
        cur = (e, j - 1)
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
    for owner, loc_, text_, key in pending_captions:
        if by_id[owner].get("role") == "CAPTION":
            continue
        if key in labels:
            b.add("REFERENCE", owner, loc_, text_, refKind="caption", target=f"{key[0]} {key[1]}",
                  targetCandidates=[labels[key]])
        else:
            diagnostics.append(dict(code="UNRESOLVED_CAPTION_REFERENCE", element=owner, label=" ".join(key)))
    by_id = {e["localId"]: e for e in b.elements}
    for row_id, row_refs in tables_refs.items():
        ids = [footnotes[r["target"]]["localId"] for r in row_refs if r["target"] in footnotes]
        by_id[row_id]["contextRefs"] += ids
    return root


# ---------------------------------------------------------------- DOCX

def _local(tag):
    return tag.rsplit("}", 1)[-1]


NOTE_RE = re.compile(r"^\s*(?:>\s*)?(?:\[!NOTE\]|(?:note|注記|注)\s*[:：])", re.IGNORECASE)
CAPTION_RE = re.compile(r"^\s*(table|figure|fig\.|表|図)\s*(\d+(?:[-.]\d+)*)", re.IGNORECASE)


def _own(node):
    """Descendants of node, not entering nested tables (their cells own their content)."""
    for child in node:
        yield child
        if child.tag != W + "tbl":
            yield from _own(child)


def _docx_text(node, original=False):
    parts = []

    def walk(n):
        for child in n:
            if child.tag == W + "txbxContent" or (child.tag == W + "ins" and original):
                continue
            if child.tag == W + "delText":
                if original:
                    parts.append(child.text or "")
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


def _archive_hash(archive, info, cancel_event=None):
    """Hash embedded media without materializing its decompressed bytes."""
    digest, size = hashlib.sha256(), 0
    with archive.open(info) as member:
        while chunk := member.read(1024 * 1024):
            _check_cancel(cancel_event)
            size += len(chunk)
            if size > MAX_IMAGE_BYTES:
                return None
            digest.update(chunk)
    return digest.hexdigest()


def _docx(b, data, diagnostics, view="FINAL"):
    if view not in TRACKED_VIEWS:
        raise ValueError(f"Unknown tracked-change view: {view}")
    original = view == "ORIGINAL"

    def _docx_text_view(node):
        return _docx_text(node, original)

    with zipfile.ZipFile(data) as archive:
        names = archive.namelist()
        root_xml = _read_xml(archive, "word/document.xml", diagnostics)
        if root_xml is None:
            raise ValueError("word/document.xml is missing")
        foot_xml = _read_xml(archive, "word/footnotes.xml", diagnostics)
        end_xml = _read_xml(archive, "word/endnotes.xml", diagnostics)
        comments_xml = _read_xml(archive, "word/comments.xml", diagnostics)
        media = {}
        for n in names:
            _check_cancel(b.cancel_event)
            if n.startswith("word/media/"):
                info = archive.getinfo(n)
                media[n] = None if info.file_size > MAX_IMAGE_BYTES else _archive_hash(archive, info, b.cancel_event)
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
        made = []
        for ref in [n for n in _own(node) if n.tag in (W + "footnoteReference", W + "endnoteReference",
                                                         W + "commentReference")]:
            e = b.add("REFERENCE", owner, loc(path), None, quality=None, refKind=_local(ref.tag).replace("Reference", ""),
                      target=ref.get(W + "id"))
            note_refs.append(e)
            made.append(e)
        return made

    def links_of(node, owner, path):
        for h in [n for n in _own(node) if n.tag == W + "hyperlink"]:
            rid = h.get(R + "id")
            target, mode = rels.get(rid, (None, None)) if rid else (h.get(W + "anchor"), "Anchor")
            b.add("REFERENCE", owner, loc(path), _docx_text_view(h), quality=None, refKind="hyperlink",
                  target=target, targetMode=mode, relationshipId=rid,
                  diagnostics=["EXTERNAL_RELATIONSHIP_NOT_FETCHED"] if mode == "External" else None)
        own = list(_own(node))
        instructions = [(i.text or "") for i in own if i.tag == W + "instrText"] \
            + [f.get(W + "instr") or "" for f in own if f.tag == W + "fldSimple"]
        for instruction in instructions:
            m = re.match(r"\s*(REF|PAGEREF)\s+(\S+)", instruction)
            if m:
                b.add("REFERENCE", owner, loc(path), None, quality=None, refKind="field-" + m.group(1).lower(),
                      target=m.group(2), targetMode="Anchor")

    def tracked(node, element):
        ins = ["".join(t.text or "" for t in x.iter(W + "t")) for x in node.iter(W + "ins")]
        dele = ["".join(t.text or "" for t in x.iter(W + "delText")) for x in node.iter(W + "del")]
        if ins or dele or node.find(".//" + W + "moveFrom") is not None or node.find(".//" + W + "moveTo") is not None:
            element["trackedChanges"] = dict(inserted=ins, deleted=dele, textView=TRACKED_VIEWS[view])
            element.setdefault("diagnostics", []).append("TRACKED_CHANGES_PRESENT")

    def paragraph(p, path, owner):
        style_node = p.find(f"{W}pPr/{W}pStyle")
        style = style_node.get(W + "val") if style_node is not None else ""
        text = _docx_text_view(p)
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
        elif text.strip() and (style.lower() == "note" or NOTE_RE.match(text)):
            e = b.add("NOTE", owner, loc(path), text, style=style or None, noteKind="body")
        elif text.strip():
            e = b.add("PARAGRAPH", owner, loc(path), text, style=style or None,
                      role="CAPTION" if style.lower() == "caption" else None)
        else:
            e = None
        if e:
            tracked(p, e)
            produced.append(e)
            refs_of(p, e["localId"], path)
            links_of(p, e["localId"], path)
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
                part = "word/" + target if target and mode == "Internal" and not target.startswith("/") else None
                too_large = part in media and media[part] is None
                produced.append(b.add("FIGURE", owner, loc(path), None, quality="VISUAL_ONLY", relationshipId=rid,
                                      target=target, targetMode=mode, imageHash=media.get(part),
                                      diagnostics=["SEMANTIC_ANALYSIS_PENDING"]
                                      + (["EXTERNAL_RELATIONSHIP_NOT_FETCHED"] if mode == "External" else [])
                                      + (["IMAGE_TOO_LARGE_NOT_HASHED"] if too_large else [])))
            if not any(x["kind"] == "FIGURE" for x in produced):
                produced.append(b.unknown(owner, loc(path), "DRAWING_WITHOUT_IMAGE_RELATIONSHIP", "docx.drawing"))
        if has_textbox:
            produced.append(b.unknown(owner, loc(path), "TEXTBOX_UNSUPPORTED", "docx.textbox"))
        return produced

    budget = dict(cells=0, exceeded=False)
    row_notes = []

    def table(tbl, path, owner, depth=1):
        if depth > MAX_NEST:
            b.unknown(owner, loc(path), "NESTING_LIMIT_EXCEEDED", "docx.deep-nesting")
            return None
        t = b.add("TABLE", owner, loc(path), None, quality="EXACT_TEXT")
        if tbl.find(f"{W}tblPr/{W}tblCaption") is not None:
            t["caption"] = tbl.find(f"{W}tblPr/{W}tblCaption").get(W + "val")
        origins, rows = {}, tbl.findall(W + "tr")
        t["rowCount"] = len(rows)
        header_ids = []
        for r_no, tr in enumerate(rows):
            _check_cancel(b.cancel_event)
            if budget["exceeded"]:
                break
            is_header = tr.find(f"{W}trPr/{W}tblHeader") is not None
            row = b.add("TABLE_ROW", t["localId"], loc(f"{path}/tr[{r_no + 1}]"), None, quality=None, rowIndex=r_no,
                        isHeader=is_header)
            if r_no and not is_header:
                row["contextRefs"] = [t["localId"]] + header_ids
            elif r_no:
                row["contextRefs"] = [t["localId"]]
            row_refs = []
            row_notes.append((row, row_refs))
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
                budget["cells"] += 1
                if budget["cells"] > MAX_TABLE_CELLS:
                    budget["exceeded"] = True
                    b.unknown(row["localId"], loc(cpath), "TABLE_TOO_LARGE", "docx.large-table")
                    break
                ptexts = [_docx_text_view(p) for p in tc.findall(W + "p")]
                cell = b.add("TABLE_CELL", row["localId"], loc(cpath), "\n".join(ptexts), row=r_no, column=col,
                             colSpan=span, rowSpan=1, isEmpty=not any(x.strip() for x in ptexts))
                if is_header:
                    header_ids.append(cell["localId"])
                tracked(tc, cell)
                if vm is not None:
                    origins[col] = cell
                else:
                    origins.pop(col, None)
                row_refs.extend(x for x in refs_of(tc, cell["localId"], cpath) if x["refKind"] != "comment")
                links_of(tc, cell["localId"], cpath)
                for k, nested in enumerate(tc.findall(W + "tbl")):
                    table(nested, f"{cpath}/tbl[{k + 1}]", cell["localId"], depth + 1)
                col += span
        return t

    diagnostics_ = b.diagnostics
    counters = {}
    b.expected = []
    for node in (body if body is not None else []):
        _check_cancel(b.cancel_event)
        tag = _local(node.tag)
        counters[tag] = counters.get(tag, 0) + 1
        path = f"body/{tag}[{counters[tag]}]"
        if tag != "sectPr":
            b.expected.append(path)
        if tag == "p":
            made = paragraph(node, path, parent())
            if made and made[0]["kind"] == "NOTE" and state["last"] is not None:
                made[0]["targetCandidates"] = [state["last"]["localId"]]
            if not made:
                b.blank.append(path)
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
            _check_cancel(b.cancel_event)
            if note.get(W + "type") in ("separator", "continuationSeparator", "continuationNotice"):
                continue
            nid = note.get(W + "id")
            text = "\n".join(_docx_text_view(p) for p in note.findall(W + "p"))
            part = f"word/{label}s.xml"
            e = b.add("FOOTNOTE", doc["localId"], loc(f"{label}s/{label}[id={nid}]", part), text, label=nid, noteKind=label)
            notes[(label, nid)] = e
    if comments_xml is not None:
        for comment in comments_xml.findall(W + "comment"):
            _check_cancel(b.cancel_event)
            cid = comment.get(W + "id")
            text = "\n".join(_docx_text_view(p) for p in comment.findall(W + "p"))
            notes[("comment", cid)] = b.add("NOTE", doc["localId"], loc(f"comments/comment[id={cid}]",
                                            "word/comments.xml"), text, noteKind="comment", label=cid,
                                            author=comment.get(W + "author"), date=comment.get(W + "date"))
    for row, row_refs in row_notes:
        row.setdefault("contextRefs", [])
        row["contextRefs"] += [notes[(r["refKind"], r["target"])]["localId"] for r in row_refs
                               if (r["refKind"], r["target"]) in notes]
    for ref in note_refs:
        target = notes.get((ref["refKind"], ref["target"]))
        if target:
            ref["targetCandidates"] = [target["localId"]]
        else:
            diagnostics_.append(dict(code="UNRESOLVED_NOTE_REFERENCE", element=ref["localId"], label=ref["target"]))
    for name, xml_root in sorted(hf.items()):
        for k, p in enumerate(xml_root.findall(W + "p")):
            _check_cancel(b.cancel_event)
            text = _docx_text_view(p)
            if text.strip():
                b.add("HEADER_FOOTER", doc["localId"], loc(f"p[{k + 1}]", name), text, partName=name)
    handled = {"word/document.xml", "word/footnotes.xml", "word/endnotes.xml", "word/comments.xml",
               "word/_rels/document.xml.rels",
               "[Content_Types].xml"} | set(hf)
    for name in sorted(names):
        if name in handled or name.endswith("/") or name.startswith(("_rels/", "docProps/", "word/media/",
                                                                     "word/theme/")) or name.endswith(".rels"):
            continue
        b.unknown(doc["localId"], loc("/", name), "PART_NOT_DECOMPOSED", "docx.part:" + name)
    return doc


# ---------------------------------------------------------------- PDF

def _mul(m, n):
    return [m[0] * n[0] + m[1] * n[2], m[0] * n[1] + m[1] * n[3], m[2] * n[0] + m[3] * n[2],
            m[2] * n[1] + m[3] * n[3], m[4] * n[0] + m[5] * n[2] + n[4], m[4] * n[1] + m[5] * n[3] + n[5]]


def _apply(m, x, y):
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


def _page_transform(page):
    """Matrix [a,b,c,d,e,f] taking PDF user space to the displayed (rotated, cropped) top-left point space."""
    media = [float(x) for x in page.mediabox]
    crop = [float(x) for x in page.cropbox]
    rotation = int(page.get("/Rotate", 0) or 0) % 360
    x0, y0, x1, y1 = crop
    w, h = x1 - x0, y1 - y0
    matrices = {0: [1, 0, 0, -1, -x0, y0 + h], 90: [0, 1, 1, 0, -y0, -x0],
                180: [-1, 0, 0, 1, x0 + w, -y0], 270: [0, -1, -1, 0, y0 + h, x0 + w]}
    matrix = matrices.get(rotation, matrices[0])
    size = [h, w] if rotation in (90, 270) else [w, h]
    return dict(rotation=rotation, mediaBox=media, cropBox=crop, matrix=matrix, displaySize=size,
                rotationSupported=rotation in matrices)


def _display_box(matrix, rect):
    xa, ya = _apply(matrix, rect[0], rect[1])
    xb, yb = _apply(matrix, rect[2], rect[3])
    return [round(min(xa, xb), 3), round(min(ya, yb), 3), round(max(xa, xb), 3), round(max(ya, yb), 3)]


def _scan_content(page, reader):
    """Image placements (user-space rects), whether text is drawn invisibly (Tr 3)."""
    from pypdf.generic import ContentStream
    contents = page.get_contents()
    if contents is None:
        return [], False, []
    xobjects = (page.get("/Resources") or {}).get("/XObject")
    xobjects = xobjects.get_object() if xobjects is not None else {}
    ctm, stack, render, placements, invisible = [1, 0, 0, 1, 0, 0], [], 0, [], False
    identity = [1, 0, 0, 1, 0, 0]
    tlm, leading, fragments = list(identity), 0.0, []

    def show(operands):
        parts = operands[0] if operands and isinstance(operands[0], list) else operands[-1:]
        shown = "".join(x if isinstance(x, str) else "" for x in parts)
        if shown.strip():
            fragments.append((shown, *_apply(_mul(tlm, ctm), 0, 0)))
    for operands, op in ContentStream(contents, reader).operations:
        if op == b"q":
            stack.append((list(ctm), render))
        elif op == b"Q" and stack:
            ctm, render = stack.pop()
        elif op == b"cm" and len(operands) == 6:
            ctm = _mul([float(x) for x in operands], ctm)
        elif op == b"BT":
            tlm = list(identity)
        elif op in (b"Td", b"TD") and len(operands) == 2:
            if op == b"TD":
                leading = -float(operands[1])
            tlm = _mul([1, 0, 0, 1, float(operands[0]), float(operands[1])], tlm)
        elif op == b"Tm" and len(operands) == 6:
            tlm = [float(x) for x in operands]
        elif op == b"TL" and operands:
            leading = float(operands[0])
        elif op == b"T*":
            tlm = _mul([1, 0, 0, 1, 0, -leading], tlm)
        elif op == b"Tr" and operands:
            render = int(operands[0])
        elif op in (b"Tj", b"TJ", b"'", b'"'):
            if op in (b"'", b'"'):
                tlm = _mul([1, 0, 0, 1, 0, -leading], tlm)
            show(operands)
            invisible = invisible or render == 3
        elif op == b"Do" and operands:
            target = xobjects.get(operands[0])
            if target is not None and target.get_object().get("/Subtype") == "/Image":
                corners = [_apply(ctm, x, y) for x, y in ((0, 0), (1, 0), (0, 1), (1, 1))]
                xs, ys = [c[0] for c in corners], [c[1] for c in corners]
                placements.append((str(operands[0]).lstrip("/"), [min(xs), min(ys), max(xs), max(ys)]))
    return placements, invisible, fragments


def _layout_findings(fragments, width):
    """Column / borderless-table suspicions from text-origin positions (display points); never reorders text."""
    rows = {}
    for text, x, y in fragments:
        rows.setdefault(round(y), []).append((round(x), text))
    findings = []
    table_rows = [sorted(r) for r in rows.values() if len(r) >= 3]
    shapes = {}
    for r in table_rows:
        shapes.setdefault(tuple(x for x, _ in r), []).append(r)
    for xs, same in shapes.items():
        if len(same) >= 3:
            findings.append(("BORDERLESS_TABLE_SUSPECTED", list(xs)))
    if not findings:
        split = [sorted(r) for r in rows.values() if len(r) == 2 and r[0][0] != r[1][0]]
        wide = [r for r in split if abs(r[1][0] - r[0][0]) >= 0.3 * width]
        if len(wide) >= 2:
            findings.append(("MULTI_COLUMN_SUSPECTED", sorted({r[0][0] for r in wide} | {r[1][0] for r in wide})))
    return findings


def _spec(kind, locator, text=None, quality="EXACT_TEXT", **extra):
    return dict(kind=kind, locator=locator, text=text, quality=quality, extra=extra)


def _pdf_page_specs(reader, page, number):
    tr = _page_transform(page)
    matrix = tr["matrix"]
    base = dict(kind="pdf", page=number, coordinateSystem="page-top-left-pt", rotation=tr["rotation"],
                cropBox=tr["cropBox"], userToDisplay=matrix)
    info = dict(rotation=tr["rotation"], mediaBox=tr["mediaBox"], cropBox=tr["cropBox"],
                displaySize=tr["displaySize"], userToDisplay=matrix)
    specs, diags = [], []
    if not tr["rotationSupported"]:
        diags.append(dict(code="UNSUPPORTED_ROTATION", page=number, rotation=tr["rotation"]))
    text = page.extract_text() or ""
    images = list(page.images)
    annots = [a.get_object() for a in (page.get("/Annots") or [])]
    placements, invisible, raw_fragments = _scan_content(page, reader)
    fragments = [(t, *_apply(matrix, x, y)) for t, x, y in raw_fragments]
    display_placements = [(name, _display_box(matrix, rect), rect) for name, rect in placements]
    page_diag = []
    findings = _layout_findings(fragments, tr["displaySize"][0])
    for code, xs in findings:
        diags.append(dict(code=code, page=number, columnX=xs))
        page_diag.append(code)
    if invisible:
        diags.append(dict(code="INVISIBLE_TEXT_PRESENT", page=number))
        page_diag.append("INVISIBLE_TEXT_PRESENT")
    overlap = any(box[0] <= x <= box[2] and box[1] <= y <= box[3]
                  for _, box, _ in display_placements for _, x, y in fragments)
    if overlap:
        diags.append(dict(code="TEXT_OVERLAPS_FIGURE", page=number))
        page_diag.append("TEXT_OVERLAPS_FIGURE")
    if fragments:
        xs, ys = [f[1] for f in fragments], [f[2] for f in fragments]
        info["textOriginBounds"] = [round(min(xs), 3), round(min(ys), 3), round(max(xs), 3), round(max(ys), 3)]
    stripped = text.strip()
    if stripped:
        bad = sum(1 for c in stripped if c == "�" or (ord(c) < 32 and c not in "\n\t\r"))
        if bad and bad / len(stripped) > 0.05:
            specs.append(_spec("UNKNOWN_REGION", dict(base, bbox=None), text, "UNPARSED",
                               reason="TEXT_LAYER_GARBLED", requiredCapability="pdf.ocr"))
        else:
            for block in re.split(r"\n\s*\n", stripped):
                specs.append(_spec("PARAGRAPH", dict(base, bbox=None), block, "TEXT_LAYER_ORDER_UNVERIFIED",
                                   pageInfo=info, diagnostics=["READING_ORDER_UNVERIFIED", "BBOX_UNAVAILABLE"]
                                   + page_diag))
    elif not images:
        specs.append(_spec("UNKNOWN_REGION", dict(base, bbox=None), None, "UNPARSED", reason="NO_TEXT_LAYER",
                           requiredCapability="pdf.ocr", pageInfo=info))
    for code, xs in findings:
        if code == "BORDERLESS_TABLE_SUSPECTED":
            specs.append(_spec("UNKNOWN_REGION", dict(base, bbox=None), None, "UNPARSED", reason=code,
                               requiredCapability="pdf.table-detection", columnX=xs))
    for k, image in enumerate(images):
        placed = next(((box, rect) for name, box, rect in display_placements
                       if str(image.name).startswith(name)), None)
        extra = dict(imageName=image.name, imageHash=None, bboxUserSpace=placed[1] if placed else None)
        diag = ["SEMANTIC_ANALYSIS_PENDING"] + ([] if placed else ["BBOX_UNAVAILABLE"])
        if len(image.data) > MAX_IMAGE_BYTES:
            diag.append("IMAGE_TOO_LARGE_NOT_HASHED")
        else:
            extra["imageHash"] = hashlib.sha256(image.data).hexdigest()
        if overlap:
            diag.append("TEXT_OVERLAPS_FIGURE")
        specs.append(_spec("FIGURE", dict(base, bbox=placed[0] if placed else None, imageIndex=k), None,
                           "VISUAL_ONLY", diagnostics=diag, **extra))
    for annot in annots:
        rect = [float(x) for x in annot.get("/Rect", [])]
        loc = dict(base, bbox=_display_box(matrix, rect) if len(rect) == 4 else None)
        uri = (annot.get("/A") or {}).get("/URI") if hasattr(annot.get("/A") or {}, "get") else None
        if annot.get("/Subtype") == "/Link":
            specs.append(_spec("REFERENCE", loc, None, None, refKind="link", target=str(uri) if uri else None))
        else:
            specs.append(_spec("NOTE", loc, str(annot.get("/Contents") or ""),
                               annotationType=str(annot.get("/Subtype"))))
    specs.append(_spec("UNKNOWN_REGION", dict(base, bbox=_display_box(matrix, tr["cropBox"])), None, "UNPARSED",
                       reason="VECTOR_DRAWING_NOT_ENUMERATED", requiredCapability="pdf.vector-enumeration"))
    return specs, diags


class UnitStore:
    """Per-page confirmed-unit files keyed by source hash + parser version + settings; written atomically."""

    def __init__(self, root, key):
        self.dir = Path(root) / key[:24]
        self.dir.mkdir(parents=True, exist_ok=True)
        self.key = key
        self.reused = self.computed = 0

    def _file(self, number):
        return self.dir / f"page-{number:06d}.json"

    def load(self, number):
        try:
            unit = json.loads(self._file(number).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return unit if unit.get("key") == self.key and unit.get("page") == number else None

    def save(self, number, specs, diags):
        atomic_write(self._file(number), json.dumps(dict(key=self.key, page=number, specs=specs, diagnostics=diags),
                                                    sort_keys=True))


def atomic_write(path, text):
    path = Path(path)
    import tempfile
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".stage-", delete=False) as stream:
            tmp = Path(stream.name)
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def manifest_path(directory, document_id, revision_id, source_hash, tracked_view="FINAL", expected_units=None):
    """Separate identical source bytes belonging to different logical documents or views."""
    binding = [document_id, revision_id, source_hash, PARSER_VERSION, tracked_view, expected_units]
    key = hashlib.sha256(json.dumps(binding, separators=(",", ":")).encode()).hexdigest()[:24]
    return Path(directory) / f"manifest-{source_hash[:16]}-{key}.json"


def existing_manifest_path(directory, document_id, revision_id, source_hash):
    """Prefer the bound manifest; legacy files still require identity validation by the caller."""
    path = manifest_path(directory, document_id, revision_id, source_hash)
    return path if path.is_file() else Path(directory) / f"manifest-{source_hash[:16]}.json"


def publish_manifest(directory, manifest, tracked_view):
    """Publish once per binding, rejecting conflicting results for the same input."""
    import tempfile
    source_hash = manifest["source"]["hash"]
    path = manifest_path(directory, manifest["documentId"], manifest["revisionId"], source_hash, tracked_view,
                         manifest.get("expectedUnitCountOverride"))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".stage-", delete=False) as stream:
            tmp = Path(stream.name)
            json.dump(manifest, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(tmp, path)
        except FileExistsError:
            previous = json.loads(path.read_text(encoding="utf-8"))
            # Resume counters and execution diagnostics may differ without changing the structure.
            fields = ("documentId", "revisionId", "parserVersion", "source", "trackedChangeView",
                      "expectedUnits", "elements", "status")
            if any(previous.get(k) != manifest.get(k) for k in fields):
                raise ValueError("Conflicting structure manifest for the same source binding")
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    return path


def _pdf(b, data, diagnostics, expected_units, store=None, cancel_event=None):
    from pypdf import PdfReader
    reader = PdfReader(data)
    if reader.is_encrypted:
        raise ValueError("Encrypted PDF is unsupported")
    count = len(reader.pages)
    if count > MAX_UNITS:
        raise ValueError("Too many pages")
    doc = b.add("DOCUMENT", None, dict(kind="pdf", page=None), None, quality=None, format="pdf", pageCount=count)
    b.expected = list(range(1, (expected_units if expected_units is not None else count) + 1))
    if expected_units is not None and expected_units != count:
        diagnostics.append(dict(code="EXPECTED_UNIT_MISMATCH", expected=expected_units, actual=count))
    for number in range(count + 1, (expected_units or 0) + 1):
        b.unknown(doc["localId"], dict(kind="pdf", page=number, bbox=None), "EXPECTED_PAGE_MISSING", "pdf.page")
    for number in range(1, count + 1):
        _check_cancel(cancel_event)
        unit = store.load(number) if store else None
        if unit:
            store.reused += 1
            specs, diags = unit["specs"], unit["diagnostics"]
        else:
            try:
                specs, diags = _pdf_page_specs(reader, reader.pages[number - 1], number)
            except Exception as error:
                base = dict(kind="pdf", page=number, coordinateSystem="page-top-left-pt", bbox=None)
                b.unknown(doc["localId"], base, "PAGE_EXTRACTION_FAILED", "pdf.page",
                          None)["errorType"] = type(error).__name__
                diagnostics.append(dict(code="PAGE_EXTRACTION_FAILED", page=number, errorType=type(error).__name__))
                continue
            if store:
                store.save(number, specs, diags)
                store.computed += 1
        diagnostics.extend(diags)
        for s in specs:
            b.add(s["kind"], doc["localId"], s["locator"], s["text"], quality=s["quality"], **s["extra"])
    return doc


# ---------------------------------------------------------------- manifest

def check_coverage(manifest, source_text=None):
    """Structural checks: unique ids, valid parents/contextRefs and (Markdown) line coverage by block elements."""
    elements = manifest["elements"]
    ids = [e["localId"] for e in elements]
    found = dict(duplicateIds=sorted(i for i, count in Counter(ids).items() if count > 1),
                 danglingReferences=[])
    known = set(ids)
    for e in elements:
        refs = ([e["parentLocalId"]] if e["parentLocalId"] else []) + e.get("contextRefs", []) \
            + e.get("targetCandidates", [])
        found["danglingReferences"] += [(e["localId"], r) for r in refs if r not in known]
    expected = manifest.get("expectedUnits")
    if expected is not None:
        expected_set, blank = set(expected), set(manifest.get("blankUnits", []))
        seen = set()
        for e in elements:
            loc = e["locator"]
            if manifest["format"] == "pdf" and e["kind"] != "DOCUMENT":
                seen.add(loc.get("page"))
            elif manifest["format"] == "docx" and loc.get("part") == "word/document.xml" \
                    and loc.get("path", "").startswith("body/"):
                seen.add("/".join(loc["path"].split("/")[:2]))
        found["missingUnits"] = [u for u in expected if u not in seen and u not in blank]
        found["outOfRangeUnits"] = sorted((u for u in seen if u not in expected_set and u is not None), key=str)
        leaves, dups = set(), []
        for e in elements:
            loc = e["locator"]
            if e["kind"] in ("PARAGRAPH", "SECTION", "LIST_ITEM", "TABLE_CELL", "FOOTNOTE", "CODE_BLOCK",
                             "HEADER_FOOTER", "NOTE") and loc.get("bbox", "") is not None:
                key = (e["kind"], json.dumps(loc, sort_keys=True), e.get("text"))
                if key in leaves:
                    dups.append(e["localId"])
                leaves.add(key)
        found["duplicateLeafElements"] = dups
    if source_text is not None and manifest["format"] == "markdown":
        lines = [line.rstrip("\r\n") for line in _source_lines(source_text)]
        # Difference counts avoid expanding every overlapping span into a
        # separate per-line list on large documents.
        changes = [0] * (len(lines) + 2)
        invalid = []
        for e in elements:
            if e["kind"] in LEAF_BLOCKS:
                loc = e["locator"]
                first, last = loc.get("startLine"), loc.get("endLine")
                if type(first) is not int or type(last) is not int or not 1 <= first <= last <= len(lines):
                    invalid.append(e["localId"])
                    continue
                changes[first] += 1
                changes[last + 1] -= 1
        uncovered, multiple, count = [], [], 0
        for n, line in enumerate(lines, 1):
            count += changes[n]
            if not count and line.strip():
                uncovered.append(n)
            elif count > 1:
                multiple.append(n)
        found["uncoveredLines"] = uncovered
        found["multiplyCoveredLines"] = multiple
        if invalid:
            found["invalidLineRanges"] = invalid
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


def link_table_continuations(manifest):
    """Mark TABLE elements on consecutive pages as continuation candidates; ambiguous cases are never merged."""
    tables = [e for e in manifest["elements"] if e["kind"] == "TABLE" and e["locator"].get("page")]
    by_page = {}
    for t in tables:
        by_page.setdefault(t["locator"]["page"], []).append(t)
    for t in tables:
        later = [c for c in by_page.get(t["locator"]["page"] + 1, []) if c.get("columnCount") == t.get("columnCount")]
        if later:
            t["continuationCandidates"] = [c["localId"] for c in later]
            t["continuationStatus"] = "CANDIDATE" if len(later) == 1 else "AMBIGUOUS_NOT_MERGED"
    return manifest


def decompose(path, *, document_id="DOC-001", revision_id="REV-001", expected_hash=None, expected_units=None,
              tracked_view="FINAL", out_dir=None, cancel_event=None):
    if expected_units is not None and (type(expected_units) is not int or not 0 <= expected_units <= MAX_UNITS):
        raise ValueError("expected_units must be an integer within the document unit limit")
    path = Path(path)
    _check_cancel(cancel_event)
    fmt = path.suffix.lower().lstrip(".")
    fmt = "markdown" if fmt in ("md", "markdown") else fmt
    b = Builder(cancel_event)
    status = "DECOMPOSED"
    source_text = None
    store = None
    from source_index import version
    with path.open("rb") as stream:
        stamp = version(os.fstat(stream.fileno()))
        failure = "DOCUMENT_TOO_LARGE" if stamp[2] > MAX_DOCUMENT else None
        digest_state, size = hashlib.sha256(), 0
        if failure is None:
            while chunk := stream.read(1024 * 1024):
                _check_cancel(cancel_event)
                size += len(chunk)
                if size > MAX_DOCUMENT:
                    raise ValueError("Document exceeds size limit")
                digest_state.update(chunk)
        digest = digest_state.hexdigest() if failure is None else None
        if failure is not None:
            size = stamp[2]
            b.diagnostics.append(dict(code="HASH_NOT_COMPUTED_SIZE_LIMIT"))
        if expected_hash is not None and digest is not None and digest != expected_hash:
            raise StaleSource("Source hash differs from the registered revision; decompose a new revision")
        stream.seek(0)
        if failure is None:
            try:
                if fmt == "markdown":
                    if size > MAX_TEXT:
                        raise ValueError("Markdown exceeds limit")
                    source_text = stream.read(MAX_TEXT + 1).decode("utf-8")
                    _markdown(b, source_text, b.diagnostics, path.parent)
                elif fmt == "docx":
                    _docx(b, stream, b.diagnostics, tracked_view)
                elif fmt == "pdf":
                    if out_dir is not None:
                        settings = json.dumps(dict(units=expected_units), sort_keys=True)
                        store = UnitStore(out_dir, hashlib.sha256(
                            f"{digest}|{PARSER_VERSION}|{settings}".encode()).hexdigest())
                    _pdf(b, stream, b.diagnostics, expected_units, store, cancel_event)
                else:
                    failure = "UNSUPPORTED_FORMAT"
            except DecompositionCancelled:
                raise
            except Exception as error:
                failure = f"PARSE_FAILED:{type(error).__name__}"
                b.diagnostics.append(dict(code="PARSE_FAILED", errorType=type(error).__name__, message=str(error)[:200]))
        if version(os.fstat(stream.fileno())) != stamp or version(path.stat()) != stamp:
            raise StaleSource("Source changed during decomposition; decompose a new revision")
    _check_cancel(cancel_event)
    if failure:
        b.elements.clear()
        doc = b.add("DOCUMENT", None, dict(kind="document"), None, quality=None, format=fmt or None)
        b.unknown(doc["localId"], dict(kind="document"), failure, "format:" + (fmt or "unknown"))
        status = "FAILED"
    manifest = dict(documentId=document_id, revisionId=revision_id, parserVersion=PARSER_VERSION,
                    source=dict(name=path.name, hash=digest, format=fmt, size=size),
                    format=fmt, capabilities=CAPABILITIES.get(fmt, []), status=status,
                    elements=b.elements, diagnostics=b.diagnostics)
    if b.expected is not None and not failure:
        manifest["expectedUnits"] = b.expected
        manifest["blankUnits"] = b.blank
    if expected_units is not None:
        manifest["expectedUnitCountOverride"] = expected_units
    if fmt == "docx" and not failure:
        manifest["trackedChangeView"] = TRACKED_VIEWS[tracked_view]
    link_table_continuations(manifest)
    manifest["coverage"] = check_coverage(manifest, source_text)
    unknown = [e for e in b.elements if e["kind"] == "UNKNOWN_REGION"]
    counts = {}
    for e in b.elements:
        counts[e["kind"]] = counts.get(e["kind"], 0) + 1
    manifest["summary"] = dict(elementCounts=counts, unparsedRegions=len(unknown),
                               unparsedReasons=sorted({e["reason"] for e in unknown}),
                               decomposition="COMPLETE_WITH_UNPARSED" if unknown else status,
                               semanticAnalysis="NOT_PERFORMED")
    if out_dir is not None:
        manifest["resume"] = dict(reusedUnits=store.reused if store else 0, computedUnits=store.computed if store else 0)
        if not failure:
            Path(out_dir).mkdir(parents=True, exist_ok=True)
            publish_manifest(out_dir, manifest, tracked_view)
    return manifest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source")
    parser.add_argument("--expected-hash")
    parser.add_argument("--expected-units", type=int)
    parser.add_argument("--tracked-view", choices=sorted(TRACKED_VIEWS), default="FINAL")
    parser.add_argument("--out-dir", help="Directory for atomically written per-page units and the manifest")
    args = parser.parse_args()
    print(json.dumps(decompose(args.source, expected_hash=args.expected_hash, expected_units=args.expected_units,
                               tracked_view=args.tracked_view, out_dir=args.out_dir),
                     ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
