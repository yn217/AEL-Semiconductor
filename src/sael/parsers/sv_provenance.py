"""Bounded pyslang token provenance in original, 1-based Unicode coordinates."""
from bisect import bisect_right
from array import array
import os
import re


def macro_tokens(tree, manager, sources, file_ids=None, *, limit=20000, visit_limit=2_000_000):
    """Map expanded tokens to their actual source and invocation when available.

    A command-line definition or synthesized token may have no source span.
    The caller must retain the truncated flag when presenting the result.
    """
    if not any("`" in s["text"] for s in sources):
        return dict(tokens=[], truncated=False)
    files = {s["id"]: s["text"].encode("utf8") for s in sources}
    starts = {}
    for aid, raw in files.items():
        lines, offset = array("Q", [0]), 0
        while (offset := raw.find(b"\n", offset)) >= 0:
            offset += 1
            lines.append(offset)
        starts[aid] = lines
    file_ids = file_ids or {}

    def position(loc):
        if not manager.isFileLoc(loc):
            return None
        name = str(manager.getFileName(loc))
        full = str(manager.getFullPath(loc.buffer))
        aid = file_ids.get(os.path.normcase(os.path.abspath(full))) if full else None
        if aid is None and name in files:
            aid = name
        if aid not in files:
            return None
        raw, offset = files[aid], loc.offset
        if not 0 <= offset <= len(raw):
            return None
        line = bisect_right(starts[aid], offset)
        try:
            column = len(raw[starts[aid][line - 1]:offset].decode("utf8")) + 1
        except UnicodeDecodeError:
            return None
        return aid, line, column

    def span(start, end):
        a, b = position(start), position(end)
        if not a or not b or a[0] != b[0]:
            return None
        return dict(artifactId=a[0], startLine=a[1], startColumn=a[2], endLine=b[1], endColumn=b[2])

    tokens, seen = [], set()
    visited = 0

    class Limit(Exception):
        pass

    def visit(node):
        nonlocal visited
        visited += 1
        if visited > visit_limit:
            raise Limit()
        if not getattr(node, "rawText", "") or not manager.isMacroLoc(node.location):
            return
        loc = node.location
        invocation = manager.getExpansionRange(loc)
        original = manager.getFullyOriginalLoc(loc)
        origin = position(original)
        origin_span = None
        if origin:
            aid, line, col = origin
            raw = files[aid]
            encoded = node.rawText.encode("utf8")
            if b"\n" not in encoded and raw[original.offset:original.offset + len(encoded)] == encoded:
                end_col = col + len(node.rawText)
                origin_span = dict(artifactId=aid, startLine=line, startColumn=col,
                                   endLine=line, endColumn=end_col)
        call_span = span(invocation.start, invocation.end)
        name = manager.getMacroName(loc)
        if call_span is None:
            # Nested expansions have a macro-buffer expansion range. Resolve
            # the outer invocation to its file location without guessing its
            # position from the definition's text.
            expanded = manager.getFullyExpandedLoc(loc)
            call = position(expanded)
            if call:
                aid, line, col = call
                match = re.match(rb"`([A-Za-z_][A-Za-z0-9_$]*)", files[aid][expanded.offset:])
                if match:
                    name = match[1].decode("ascii")
                    call_span = dict(artifactId=aid, startLine=line, startColumn=col,
                                     endLine=line, endColumn=col + len(match[0]))
        key = (name, repr(call_span), repr(origin_span))
        if key in seen:
            return
        if len(tokens) >= limit:
            raise Limit()
        seen.add(key)
        tokens.append(dict(name=name, invocation=call_span, origin=origin_span))

    try:
        tree.root.visit(visit)
    except Limit:
        return dict(tokens=tokens, truncated=True)
    return dict(tokens=tokens, truncated=False)
