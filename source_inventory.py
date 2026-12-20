"""Source inventory of a Markdown specification (L11 / REM-041, docs/verification-obligation-discovery-contract.md §2).

Splits a specification into SourceUnits (paragraph, list_item, table_header, table_cell, footnote, code_block) so that
a unit nobody has turned into a requirement stays visible as `unprocessed` instead of disappearing behind the candidates
that were generated. Headings are context only (parentUnitId) and are never counted. A unit is `extracted` only when a
requirement anchor of the same artifact overlaps its line span; nothing is inferred from the RTL and nothing is
written. Candidate contract: the unit kinds and fields follow the docs, which are not yet an adopted schema.
"""
import hashlib
import re

import source_completeness

PARSER_VERSION = "md-inventory-1"
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
HEADING = re.compile(r"^ {0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
LIST_ITEM = re.compile(r"^\s{0,6}(?:[-*+]|\d{1,9}[.)])\s+\S")
TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)*\|?\s*$")
FOOTNOTE = re.compile(r"^\[\^[^\]\s]+\]:\s*\S")


def _digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _cells(row):
    body = row.strip()
    body = body[1:] if body.startswith("|") else body
    body = body[:-1] if body.endswith("|") else body
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", body)]


def units(artifact_id, lines):
    """Deterministic SourceUnits for the given lines. IDs are unique within one version of the artifact."""
    result, parent, n = [], None, 0
    index, total = 0, len(lines)

    def add(kind, first, last, text, **extra):
        nonlocal n
        n += 1
        result.append(dict(id=f"{artifact_id}:U{n:05d}", artifactRef=artifact_id, kind=kind, ordinal=n,
                           parentUnitId=parent, startLine=first, endLine=last, contentDigest=_digest(text),
                           empty=not text.strip(), **extra))

    while index < total:
        line, number = lines[index], index + 1
        if not line.strip():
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
            add("code_block", number, end, "\n".join(lines[index:end]))
            index = end
            continue
        heading = HEADING.match(line)
        if heading:
            parent = f"{artifact_id}:H{number}"        # context reference only; headings are not units
            index += 1
            continue
        if TABLE_ROW.match(line) and index + 1 < total and TABLE_RULE.match(lines[index + 1]):
            for column, cell in enumerate(_cells(line)):
                add("table_header", number, number, cell, row=0, column=column)
            index += 2
            row = 1
            while index < total and TABLE_ROW.match(lines[index]):
                for column, cell in enumerate(_cells(lines[index])):
                    add("table_cell", index + 1, index + 1, cell, row=row, column=column)
                index += 1
                row += 1
            continue
        if FOOTNOTE.match(line):
            end = index + 1
            while end < total and lines[end].startswith(("    ", "\t")) and lines[end].strip():
                end += 1
            add("footnote", number, end, "\n".join(lines[index:end]))
            index = end
            continue
        if LIST_ITEM.match(line):
            end = index + 1
            while end < total and lines[end].strip() and not LIST_ITEM.match(lines[end]) \
                    and lines[end].startswith((" ", "\t")):
                end += 1
            add("list_item", number, end, "\n".join(lines[index:end]))
            index = end
            continue
        end = index + 1
        while end < total and lines[end].strip() and not (HEADING.match(lines[end]) or FENCE.match(lines[end])
                or LIST_ITEM.match(lines[end]) or FOOTNOTE.match(lines[end])
                or (TABLE_ROW.match(lines[end]) and end + 1 < total and TABLE_RULE.match(lines[end + 1]))):
            end += 1
        add("paragraph", number, end, "\n".join(lines[index:end]))
        index = end
    return result


def mark(inventory, spans):
    """Attach a disposition: `extracted` when a requirement anchor span overlaps the unit, else `unprocessed`."""
    rows = []
    for unit in inventory:
        hit = sorted({ref for ref, first, last in spans if first <= unit["endLine"] and last >= unit["startLine"]})
        rows.append(dict(unit, anchorRefs=hit, disposition="extracted" if hit else "unprocessed"))
    return rows


def build(artifact_id, lines, spans):
    """Inventory plus the completeness status. `spans` are (anchorId, firstLine, lastLine) of requirement anchors."""
    rows = mark(units(artifact_id, lines), spans)
    status = source_completeness.extraction_status([
        dict(id=row["id"], origin="spec", fetched=True, status="extracted" if row["anchorRefs"] else "unprocessed",
             diagnostics=[]) for row in rows])
    by_kind = {}
    for row in rows:
        by_kind[row["kind"]] = by_kind.get(row["kind"], 0) + 1
    return dict(artifactId=artifact_id, parserVersion=PARSER_VERSION,
                inventoryDigest=_digest("\n".join(row["contentDigest"] for row in rows)),
                unitCount=len(rows), kinds=by_kind, unprocessed=len(status["open"]),
                complete=status["complete"], units=rows)
