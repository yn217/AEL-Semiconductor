"""Source inventory of a Markdown specification (L11 / REM-041, docs/verification-obligation-discovery-contract.md §2).

Splits a specification into SourceUnits (heading, paragraph, list_item, table_header, table_cell, footnote, code_block)
so that a unit nobody has turned into a requirement stays visible as `unprocessed` instead of disappearing behind the
candidates that were generated. A heading is its own unit and the parentUnitId of what follows (children are not counted
twice). A unit is `extracted` only when one requirement anchor of the same artifact contains its whole line/column span;
an anchor that covers just part of it makes it `partial`, which stays open. Nothing is inferred from the RTL and nothing is
written. Candidate contract: the unit kinds and fields follow the docs, which are not yet an adopted schema.
"""
import hashlib
import re
import sys
from collections import OrderedDict
from array import array
import json
import tempfile
from threading import Lock
import weakref
from interval_index import IntervalIndex

import source_completeness

PARSER_VERSION = "md-inventory-6"
UNIT_KINDS = ("heading", "paragraph", "list_item", "table_header", "table_cell", "footnote", "code_block", "unparsed")


class LongLine(str):
    """Opaque source line too large for Markdown tokenization. Read it in chunks."""

    def __new__(cls, source, number):
        obj = super().__new__(cls, "")
        obj.source, obj.number = source, number
        return obj

    def chunks(self):
        column = 1
        while True:
            page = self.source.columns(self.number, column, 8192)
            yield page["text"]
            column = page["next"]
            if column is None:
                break


class IndexedLines:
    """Bounded, random-access line windows for the inventory parser.

    The parser needs lookahead and slices for multiline units. Keep only
    recently visited blocks instead of copying the entire source into RAM.
    """
    BLOCK = 32
    CACHE_BYTES = 8 * 1024 * 1024
    CACHE_BLOCKS = 64

    def __init__(self, source):
        self.source = source
        self.blocks = OrderedDict()
        self.bytes = 0

    def __len__(self):
        return self.source.lines

    def _block(self, number):
        if number in self.blocks:
            self.blocks.move_to_end(number)
            return self.blocks[number][0]
        first = number * self.BLOCK + 1
        stop = min(first + self.BLOCK, len(self) + 1)
        lines = []
        while first < stop:
            size = stop - first
            while True:
                try:
                    chunk = self.source.read(first, size)
                    break
                except ValueError as exc:
                    if size == 1:
                        if str(exc) != "Line window exceeds 1 MiB":
                            raise
                        chunk = [LongLine(self.source, first)]
                        break
                    size //= 2
            if not chunk:
                raise ValueError("Source returned an empty line window")
            lines.extend(chunk)
            first += len(chunk)
        weight = sys.getsizeof(lines) + sum(sys.getsizeof(line) for line in lines)
        self.blocks[number] = lines, weight
        self.bytes += weight
        while len(self.blocks) > 1 and (self.bytes > self.CACHE_BYTES or len(self.blocks) > self.CACHE_BLOCKS):
            _, (_, removed) = self.blocks.popitem(last=False)
            self.bytes -= removed
        return lines

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[i] for i in range(*index.indices(len(self)))]
        if index < 0:
            index += len(self)
        if not 0 <= index < len(self):
            raise IndexError(index)
        block, row = divmod(index, self.BLOCK)
        return self._block(block)[row]
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
HEADING = re.compile(r"^ {0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
LIST_ITEM = re.compile(r"^\s{0,6}(?:[-*+]|\d{1,9}[.)])\s+\S")
TABLE_ROW = re.compile(r"^[^\n]*\|[^\n]*$")
TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)*\|?\s*$")
THEMATIC = re.compile(r"^ {0,3}([-*_][ \t]*){3,}$")
FOOTNOTE = re.compile(r"^\[\^[^\]\s]+\]:\s*\S")


def _digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


PROCESSING = {"extracted": "candidate_extracted", "partial": "needs_review", "unprocessed": "unprocessed"}


def _annotate(unit, refs, disposition):
    """Attach the processing state and the SourceDisposition ledger row; no unit is classified without evidence."""
    return dict(unit, anchorRefs=refs, disposition=disposition, processingState=PROCESSING[disposition],
                classification="unclassified", reason=None,
                sourceDisposition=dict(unitId=unit.get("id"), requirementRefs=refs, classification="unclassified",
                                       reason=None, reviewRef=None))


def _cells(row):
    """(text, startColumn, endColumn) per cell; columns are 1-based and end-exclusive like anchor spans."""
    cells, text = [], row
    pieces, last = [], 0
    # Pair complete backtick runs of equal length. Unmatched runs are text.
    runs = list(re.finditer(r"`+", text))
    following, nearest = {}, {}
    for run in reversed(runs):
        length = len(run.group())
        following[run.start()] = nearest.get(length)
        nearest[length] = run.end()
    i = 0
    while i < len(text):
        char = text[i]
        if char == "\\":
            i += 2
        elif char == "`":
            end = i + 1
            while end < len(text) and text[end] == "`":
                end += 1
            i = following.get(i) or end
        else:
            if char == "|":
                pieces.append((last, i))
                last = i + 1
            i += 1
    pieces.append((last, len(text)))
    if pieces and not text[pieces[0][0]:pieces[0][1]].strip() and text.lstrip().startswith("|"):
        pieces = pieces[1:]
    if pieces and not text[pieces[-1][0]:pieces[-1][1]].strip() and text.rstrip().endswith("|"):
        pieces = pieces[:-1]
    for begin, end in pieces:
        raw = text[begin:end]
        lead = len(raw) - len(raw.lstrip())
        cells.append((raw.strip(), begin + lead + 1, begin + lead + len(raw.strip()) + 1 if raw.strip() else begin + lead + 1))
    return cells


def units(artifact_id, lines, *, emit=None):
    """Deterministic SourceUnits. Every non-blank line is inventoried except thematic breaks and table rule rows.

    Each unit carries a line/column span (columns 1-based, end exclusive, as anchor spans) and a content-derived id:
    inserting a paragraph elsewhere does not rename the other units (duplicates are told apart by occurrence)."""
    result, parent, seen, stack = [], None, {}, []
    uncertain = False
    index, total, count = 0, len(lines), 0

    def add(kind, first, last, text, start_col=1, end_col=None, notes=(), **extra):
        nonlocal parent, count, uncertain
        identity = hashlib.sha256((kind + "\0").encode("utf-8"))
        content = hashlib.sha256()
        empty = True
        opaque = False
        image = False
        long_lengths = {}
        for part in (text,) if isinstance(text, str) else text:
            if isinstance(part, LongLine):
                opaque = True
                long_lengths[part.number] = 0
                chunks = part.chunks()
            else:
                chunks = (part,)
            for chunk in chunks:
                encoded = chunk.encode("utf-8")
                identity.update(encoded)
                content.update(encoded)
                if isinstance(part, LongLine):
                    long_lengths[part.number] += len(chunk)
                if chunk.strip():
                    empty = False
                if "![" in chunk:
                    image = True
        diagnostics = (["image_unanalysed"] if image and kind != "code_block" else []) + list(notes)
        # A line we could not tokenize may change Markdown block structure.
        # Keep subsequent units open for manual review as well.
        uncertain = uncertain or opaque
        if uncertain:
            extra["opaque"] = True
        if end_col is None and last in long_lengths:
            end_col = long_lengths[last] + 1
        key = identity.hexdigest()[:12]
        seen[key] = seen.get(key, 0) + 1
        uid = f"{artifact_id}:{key}-{seen[key]}"
        count += 1
        unit = dict(id=uid, artifactRef=artifact_id, kind=kind, ordinal=count, parentUnitId=parent,
                           startLine=first, endLine=last, startColumn=start_col,
                           endColumn=end_col if end_col is not None else len(lines[last - 1]) + 1,
                           contentDigest=content.hexdigest(), empty=empty, diagnostics=diagnostics, **extra)
        if emit is None:
            result.append(unit)
        else:
            emit(unit)
        return uid

    def line_text(first, stop):
        # Preserve the exact join semantics without materializing a whole unit.
        for position in range(first, stop):
            if position != first:
                yield "\n"
            yield lines[position]

    def blank(position):
        return not lines[position].strip()

    while index < total:
        line, number = lines[index], index + 1
        if isinstance(line, LongLine):
            add("unparsed", number, number, iter((line,)))
            index += 1
            continue
        if blank(index) or THEMATIC.match(line):
            index += 1
            continue
        fence = FENCE.match(line)
        if fence:
            marker, end = fence.group(1), total
            for probe in range(index + 1, total):
                closing = FENCE.match(lines[probe])
                if closing and closing.group(1)[0] == marker[0] and len(closing.group(1)) >= len(marker) \
                        and not lines[probe].strip()[len(closing.group(1)):].strip():
                    end = probe + 1
                    break
            add("code_block", number, end, line_text(index, end))
            index = end
            continue
        heading = HEADING.match(line)
        if heading:
            level = len(heading.group(1))
            while stack and stack[-1][0] >= level:
                stack.pop()
            parent = stack[-1][1] if stack else None          # a heading hangs under the nearest shallower heading
            uid = add("heading", number, number, heading.group(2), level=level)
            stack.append((level, uid))
            parent = uid                      # following units hang under this heading; the heading itself is counted once
            index += 1
            continue
        if "|" in line and index + 1 < total and TABLE_RULE.match(lines[index + 1]) and "-" in lines[index + 1]:
            header = _cells(line)
            for column, (text, c0, c1) in enumerate(header):
                add("table_header", number, number, text, c0, c1, row=0, column=column)
            index += 2
            row = 1
            while index < total and lines[index].strip() and "|" in lines[index] and not FENCE.match(lines[index]):
                cells = _cells(lines[index])
                notes = () if len(cells) == len(header) else ("table_shape_mismatch",)
                for column, (text, c0, c1) in enumerate(cells):
                    add("table_cell", index + 1, index + 1, text, c0, c1, notes=notes, row=row, column=column,
                        rowHeader=cells[0][0], columnHeader=header[column][0] if column < len(header) else None)
                index += 1
                row += 1
            continue
        if FOOTNOTE.match(line):
            end = index + 1
            while end < total:
                if lines[end].startswith(("    ", "\t")) and lines[end].strip():
                    end += 1
                elif blank(end) and end + 1 < total and lines[end + 1].startswith(("    ", "\t")) and lines[end + 1].strip():
                    end += 2                  # a blank line between indented paragraphs stays inside the footnote
                else:
                    break
            add("footnote", number, end, line_text(index, end))
            index = end
            continue
        if LIST_ITEM.match(line):
            end = index + 1
            while end < total and lines[end].strip() and not LIST_ITEM.match(lines[end]) \
                    and lines[end].startswith((" ", "\t")):
                end += 1
            add("list_item", number, end, line_text(index, end))
            index = end
            continue
        end = index + 1
        while end < total and lines[end].strip() and not (HEADING.match(lines[end]) or FENCE.match(lines[end])
                or LIST_ITEM.match(lines[end]) or FOOTNOTE.match(lines[end]) or THEMATIC.match(lines[end])
                or ("|" in lines[end] and end + 1 < total and TABLE_RULE.match(lines[end + 1]) and "-" in lines[end + 1])):
            end += 1
        add("paragraph", number, end, line_text(index, end))
        index = end
    return result


def _covers(anchor, unit):
    """(line, column) containment of the whole unit by one anchor span."""
    return (anchor["startLine"], anchor["startColumn"]) <= (unit["startLine"], unit["startColumn"]) \
        and (anchor["endLine"], anchor["endColumn"]) >= (unit["endLine"], unit["endColumn"])


def _touches(anchor, unit):
    return (anchor["startLine"], anchor["startColumn"]) < (unit["endLine"], unit["endColumn"]) \
        and (anchor["endLine"], anchor["endColumn"]) > (unit["startLine"], unit["startColumn"])


def marker(anchors):
    """Build one interval index for all units of a specification."""
    spans = sorted((((s["startLine"], s["startColumn"]), (s["endLine"], s["endColumn"]), ref, s)
                    for ref, s in anchors), key=lambda row: (row[0], row[1], row[2]))
    index = IntervalIndex(spans)
    def classify(unit):
        if unit.get("opaque"):
            return _annotate(unit, [], "unprocessed")
        first = unit["startLine"], unit["startColumn"]
        stop = unit["endLine"], unit["endColumn"]
        # Empty table cells have a point span. Preserve containment at either
        # boundary while the predicates below retain exact exclusive semantics.
        query_first = (first[0], first[1] - 1) if first == stop else first
        query_stop = (stop[0], stop[1] + 1) if first == stop else stop
        touching_spans = list(index.overlap(query_first, query_stop))
        covering = sorted({ref for _, _, ref, span in touching_spans if _covers(span, unit)})
        touching = sorted({ref for _, _, ref, span in touching_spans if _touches(span, unit)})
        return _annotate(unit, covering or touching, "extracted" if covering else "partial" if touching else "unprocessed")
    return classify


def mark(inventory, anchors):
    """Classify whole, partial and missing anchor coverage."""
    classify = marker(anchors)
    return [classify(unit) for unit in inventory]


def build(artifact_id, lines, anchors):
    """Inventory plus the completeness status computed by source_completeness (partial counts as needing confirmation)."""
    rows = mark(units(artifact_id, lines), anchors)
    status = source_completeness.extraction_status([
        dict(id=row["id"], origin="spec", fetched=True, diagnostics=row["diagnostics"],
             status={"extracted": "extracted", "partial": "needs_confirmation"}.get(row["disposition"], "unprocessed"))
        for row in rows], expected_spec_ids=[row["id"] for row in rows])
    by_kind, by_disposition = {}, {}
    for row in rows:
        by_kind[row["kind"]] = by_kind.get(row["kind"], 0) + 1
        by_disposition[row["disposition"]] = by_disposition.get(row["disposition"], 0) + 1
    return dict(artifactId=artifact_id, parserVersion=PARSER_VERSION,
                inventoryDigest=_digest("\n".join(row["contentDigest"] for row in rows)),
                unitCount=len(rows), kinds=by_kind, dispositions=by_disposition, unprocessed=len(status["open"]),
                complete=status["complete"], units=rows)


class InventoryPages:
    """Snapshot-local temporary row store with compact indexes for filtered pages."""
    def __init__(self):
        self.file = tempfile.TemporaryFile(mode="w+b")
        self._finalize = weakref.finalize(self, self.file.close)
        self.lock = Lock()
        self.offsets = array("Q")
        self.by_disposition = {state: array("Q") for state in ("extracted", "partial", "unprocessed")}
        self.by_kind = {}
        self.by_kind_disposition = {}

    def append(self, row):
        # Called only during construction, before the store is published.
        offset = self.file.tell()
        self.file.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n")
        self.offsets.append(offset)
        self.by_disposition[row["disposition"]].append(offset)
        self.by_kind.setdefault(row["kind"], array("Q")).append(offset)
        self.by_kind_disposition.setdefault((row["kind"], row["disposition"]), array("Q")).append(offset)

    def page(self, start, size, disposition=None, kind=None):
        if kind is not None:
            offsets = (self.by_kind.get(kind, ()) if disposition is None else
                       self.by_kind_disposition.get((kind, disposition), ()))
        else:
            offsets = self.offsets if disposition is None else self.by_disposition[disposition]
        rows = []
        with self.lock:
            position = None
            for offset in offsets[start:start + size]:
                # Adjacent records can be read through the file buffer. Filtered
                # pages still seek when a skipped record creates a gap.
                if offset != position:
                    self.file.seek(offset)
                line = self.file.readline()
                position = offset + len(line)
                rows.append(json.loads(line))
        return rows, len(offsets)

    def close(self):
        self._finalize()


def build_paged(artifact_id, lines, anchors):
    """Build the same inventory as build(), retaining rows in a temporary file."""
    classify = marker(anchors)
    pages = InventoryPages()
    digest = hashlib.sha256()
    kinds, dispositions = {}, {}
    count, open_count = 0, 0

    def emit(unit):
        nonlocal count, open_count
        row = classify(unit)
        if count:
            digest.update(b"\n")
        digest.update(row["contentDigest"].encode("ascii"))
        count += 1
        kinds[row["kind"]] = kinds.get(row["kind"], 0) + 1
        state = row["disposition"]
        dispositions[state] = dispositions.get(state, 0) + 1
        if state != "extracted" or row["diagnostics"]:
            open_count += 1
        pages.append(row)

    try:
        units(artifact_id, lines, emit=emit)
        pages.file.flush()
    except BaseException:
        pages.close()
        raise
    return dict(artifactId=artifact_id, parserVersion=PARSER_VERSION, inventoryDigest=digest.hexdigest(),
                unitCount=count, kinds=kinds, dispositions=dispositions, unprocessed=open_count,
                complete=bool(count) and not open_count, pages=pages)
