"""Range anchors. Columns count Unicode scalars from one, end exclusive.

This is a lexical source map, not an HDL parser. Only unchanged snapshots
can use a stored span directly. Explicit relocation searches the file once
per request; do not run it in a listing or rendering loop.
"""
from collections import OrderedDict, deque
from hashlib import sha256
from io import TextIOWrapper
import re
from threading import Lock

from source_index import LIMIT, PAGE, IndexCancelled, advance_fence, markdown_table_cells


_known = OrderedDict()
_lock = Lock()
_sv = re.compile(
    r"(?P<module>module\s+\w+)|(?P<assign>assign\s+[\w$]+\s*=)|"
    r"(?P<assert>[\w$]+\s*:\s*assert\s+property)|"
    r"(?P<always>always(?:_ff|_comb|_latch)?)\b|(?P<if>if\s*\()|"
    r"(?P<signal>(?:logic|wire|reg)\b[^;]*)|(?P<update>\w+\s*<=)"
)
_strings_comments = re.compile(r'"(?:\\.|[^"\\])*"|\\[^\s]+|//.*|/\*.*?\*/|/\*.*$')
_directive = re.compile(r'^\s*`(define|undef|include|ifdef|ifndef|elsif|else|endif|timescale|default_nettype|'
                        r'resetall|celldefine|endcelldefine|line|pragma|unconnected_drive|nounconnected_drive)\b')


def _identifier_boundary(text, start, end):
    """Reject an SV identifier fragment embedded in another identifier."""
    def identifier_char(char):
        return char.isalnum() or char in '_$'
    return not (start > 0 and identifier_char(text[start]) and identifier_char(text[start-1]) or
                end < len(text) and identifier_char(text[end-1]) and identifier_char(text[end]))


def _code(text, in_comment=False):
    """Mask comments, strings and escaped identifiers without changing columns."""
    if in_comment:
        end = text.find("*/")
        if end < 0:
            return " " * len(text), True
        text = " " * (end + 2) + text[end + 2:]
    fragments = []
    start = 0
    for token in _strings_comments.finditer(text):
        fragments.extend((text[start:token.start()], " " * len(token[0])))
        start = token.end()
        if token[0].startswith("/*") and not token[0].endswith("*/"):
            return "".join(fragments), True
    return "".join(fragments) + text[start:], False


def _span(first, left, last, right):
    return dict(startLine=first, startColumn=left, endLine=last, endColumn=right)


def source_map(source, first=1, size=PAGE):
    """Yield lightweight navigation locations for a single visible page."""
    md = source.path.suffix.lower() in (".md", ".markdown")
    if md:
        context = source.markdown_blocks(first, include_math=True)
        fence, in_comment, math = context["fence"], context["comment"], context["math"]
    else:
        context = source.sv_context(first)
        in_comment = context["block"]
        continuation = False
        # A page may begin inside a continued preprocessor directive.
        for previous in range(first - 1, max(0, first - 65), -1):
            row = next(iter(source.read(previous, 1)), "")
            if not row.rstrip().endswith("\\"):
                break
            if _directive.match(row):
                continuation = True
                break
        else:
            continuation = first > 65
    for n, text in enumerate(source.read(first, size), first):
        if md:
            marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)", text)
            if fence:
                if marker:
                    fence = advance_fence(fence, marker[1].encode(), marker[2].encode())
                continue
            if in_comment:
                in_comment = "-->" not in text
                continue
            if re.match(r"^ {0,3}<!--", text):
                in_comment = "-->" not in text
                continue
            if marker and not math:
                fence = advance_fence(None, marker[1].encode(), marker[2].encode())
                continue
            if re.fullmatch(r" {0,3}\$\$[ \t]*", text):
                math = not math
                continue
            if math:
                continue
            if text.strip().startswith("|"):
                cells = markdown_table_cells(text)
                offset = text.index("|") + 1
                for cell in cells:
                    value = cell.strip()
                    if value:
                        start = offset + len(cell) - len(cell.lstrip())
                        yield "cell", _span(n, start + 1, n, start + len(value) + 1)
                    offset += len(cell) + 1
            else:
                for sentence in re.finditer(r"[^\s。！？][^。！？]*[。！？]?", text):
                    yield "sentence", _span(n, sentence.start()+1, n, sentence.end()+1)
        else:
            code, in_comment = _code(text, in_comment)
            directive = bool(_directive.match(code)) or continuation
            continuation = directive and text.rstrip().endswith("\\")
            if directive:
                continue
            for match in _sv.finditer(code):
                end = match.end()
                if match.lastgroup in ("assign", "update"):
                    semi = code.find(";", end)
                    end = semi + 1 if semi >= 0 else len(code)
                yield match.lastgroup, _span(n, match.start()+1, n, end+1)


def _extract(lines, span):
    start, end = span["startColumn"] - 1, span["endColumn"] - 1
    if start < 0 or end < 0 or start > len(lines[0]) or end > len(lines[-1]):
        return None
    if len(lines) == 1:
        return lines[0][start:end]
    return "\n".join([lines[0][start:], *list(lines)[1:-1], lines[-1][:end]])


def _result(status, candidates=()):
    return dict(status=status, candidates=list(candidates),
                span=candidates[0] if status == "resolved" else None,
                semanticStatus="unsupported")


def _remember(digest, text):
    if len(text) <= 4096:
        with _lock:
            _known[digest] = text
            if len(_known) > 256:
                _known.popitem(last=False)


def _windows(source, count):
    rows = deque()
    sizes = deque()
    total = 0
    with source.path.open("rb") as stream:
        source.check(stream)

        for n in range(1, source.lines + 1):
            raw = stream.readline(LIMIT + 1)
            total += len(raw)
            sizes.append(len(raw))
            if total > LIMIT:
                raise _AnchorWindowLimit("Anchor window exceeds 1 MiB")
            rows.append(raw.removesuffix(b"\n").removesuffix(b"\r").decode("utf8"))
            if len(rows) == count:
                yield n - count + 1, rows
                rows.popleft()
                total -= sizes.popleft()
        source.check(stream)


class _AnchorWindowLimit(ValueError):
    """A lexical relocation window exceeds the bounded scan budget."""


def _search_single_line_text(source, needle, original_line, cancel_event):
    """Search text in bounded chunks, including lines larger than the preview limit."""
    def advance(point, text):
        line, column = point
        count = text.count("\n")
        return (line + count, len(text) - text.rfind("\n")) if count else (line, column + len(text))

    matches, carry, origin, changed = [], "", (1, 1), False
    with source.path.open("rb") as raw:
        source.check(raw)
        stream = TextIOWrapper(raw, encoding="utf8", newline=None)
        try:
            while chunk := stream.read(65536):
                if cancel_event is not None and cancel_event.is_set():
                    raise IndexCancelled("Anchor relocation canceled")
                data = carry + chunk
                pos = data.find(needle)
                while pos >= 0:
                    start = advance(origin, data[:pos])
                    end = advance(start, needle)
                    matches.append(_span(*start, *end))
                    if len(matches) == 2:
                        break
                    pos = data.find(needle, pos + 1)
                if len(matches) == 2:
                    break
                cut = max(0, len(data) - len(needle) + 1)
                consumed = data[:cut]
                pieces = consumed.split("\n")
                for index, piece in enumerate(pieces):
                    if origin[0] + index == original_line and piece.strip():
                        changed = True
                origin = advance(origin, consumed)
                carry = data[cut:]
            source.check(raw)
        finally:
            stream.detach()
    return _result("ambiguous", matches) if len(matches) > 1 else (
        _result("resolved", matches) if matches else _result("changed" if changed else "missing"))


def _search_single_line_hash(source, span, digest, cancel_event, budget=250000):
    """Check every column before declaring a hash-only anchor unique.

    A bounded scan that cannot finish never authorizes navigation.
    """
    width = span["endColumn"] - span["startColumn"]
    if width < 1 or width > 4096:
        return _result("changed")
    sv = source.path.suffix.lower() in (".sv", ".svh")
    matches, in_comment, continuation, checked = [], False, False, 0
    def finish(status):
        with source.path.open("rb") as stream:
            source.check(stream)
        return _result(status, matches)
    for line, rows in _windows(source, 1):
        if cancel_event is not None and cancel_event.is_set():
            raise IndexCancelled("Anchor relocation canceled")
        raw = rows[0]
        code = raw
        directive_start = None
        if sv:
            code, in_comment = _code(raw, in_comment)
            directive_match = _directive.match(code)
            directive = bool(directive_match)
            excluded = directive or continuation
            was_continuation = continuation
            continuation = excluded and raw.rstrip().endswith("\\")
            if excluded and (was_continuation or not directive):
                continue
            if directive:
                directive_start = len(raw) - len(raw.lstrip())
        for start in range(max(0, len(raw) - width + 1)):
            if directive_start is not None and start not in (0, directive_start):
                continue
            # Bound examined positions as well as hashing work on long lines.
            checked += 1
            if checked > budget:
                return finish("changed")
            if sv:
                fragment = raw[start:start + width]
                left = len(fragment) - len(fragment.lstrip())
                right = len(fragment.rstrip())
                if left >= right or code[start + left] != raw[start + left]:
                    continue
                if not _identifier_boundary(code, start + left, start + right):
                    continue
            if checked * width > 16 * 1024 * 1024:
                return finish("changed")
            if sha256(raw[start:start + width].encode()).hexdigest() == digest:
                matches.append(_span(line, start + 1, line, start + width + 1))
                if len(matches) == 2:
                    return finish("ambiguous")
    return finish("resolved" if matches else "missing")


def _search_multiline_hash(source, span, digest, cancel_event, budget=250000):
    """Find exact multiline text when only the reviewed hash survives."""
    count = span["endLine"] - span["startLine"] + 1
    end = span["endColumn"] - 1
    if count < 2 or count > PAGE or end < 0:
        return _result("changed")
    sv = source.path.suffix.lower() in (".sv", ".svh")
    matches, checked, hashed, in_comment, continuation = [], 0, 0, False, False

    def finish(status):
        with source.path.open("rb") as stream:
            source.check(stream)
        return _result(status, matches)

    for line, rows in _windows(source, count):
        if cancel_event is not None and cancel_event.is_set():
            raise IndexCancelled("Anchor relocation canceled")
        first, last = rows[0], rows[-1]
        code = first
        excluded = False
        directive_start = None
        if sv:
            code, in_comment = _code(first, in_comment)
            directive = bool(_directive.match(code))
            excluded = directive or continuation
            was_continuation = continuation
            continuation = excluded and first.rstrip().endswith("\\")
            if directive and not was_continuation:
                directive_start = len(first) - len(first.lstrip())
        if excluded and directive_start is None or end > len(last):
            continue
        tail = "\n" + "\n".join(list(rows)[1:-1]) + ("\n" if count > 2 else "") + last[:end]
        token = 0
        for start in range(len(first) + 1):
            if directive_start is not None and start not in (0, directive_start):
                continue
            checked += 1
            if checked > budget:
                return finish("changed")
            if sv:
                token = max(token, start)
                while token < len(first) and first[token].isspace():
                    token += 1
                if token == len(first) or code[token] != first[token]:
                    continue
                if not _identifier_boundary(code, token, len(first)):
                    continue
            size = len(first) - start + len(tail)
            hashed += size
            if hashed > 16 * 1024 * 1024:
                return finish("changed")
            text = first[start:] + tail
            if sha256(text.encode()).hexdigest() == digest:
                matches.append(_span(line, start + 1, line + count - 1, end + 1))
                if len(matches) == 2:
                    return finish("ambiguous")
    return finish("resolved" if matches else "missing")


def resolve(source, anchor, search=True, *, verify_span=False, cancel_event=None):
    try:
        return _resolve(source, anchor, search, verify_span=verify_span, cancel_event=cancel_event)
    except _AnchorWindowLimit:
        # An incomplete scan cannot establish uniqueness or absence. Keep the
        # anchor unresolved instead of turning a large valid source into an API error.
        return _result("unsupported")


def _resolve(source, anchor, search=True, *, verify_span=False, cancel_event=None):
    """Return an internal status. 'changed' never authorizes an automatic jump."""
    if cancel_event is not None and cancel_event.is_set():
        raise IndexCancelled("Anchor relocation canceled")
    if anchor["locator"]["type"] != "range":
        return _result("unsupported")
    snapshot = anchor["snapshot"]
    span = snapshot["span"]
    digest = anchor["locator"]["textHash"]
    first = span["startLine"]
    count = span["endLine"] - first + 1
    if count < 1 or count > PAGE or first < 1:
        return _result("unsupported")
    # A changed document can still contain the exact reviewed range. This
    # opt-in checks the range hash without changing the stored snapshot.
    if verify_span or snapshot["contentHash"] in (source.hash, source.lf_hash):
        if span["endLine"] > source.lines:
            return _result("missing")
        try:
            text = source.range_text(first, span["startColumn"], span["endLine"],
                                     span["endColumn"], max_bytes=1024**2)
        except ValueError:
            return _result("unsupported")
        if not text or sha256(text.encode()).hexdigest() != digest:
            return _result("changed")
        _remember(digest, text)
        return _result("resolved", [span])
    if not search:
        return _result("changed")
    with _lock:
        old = _known.get(digest)
    if old is None:
        if count == 1:
            return _search_single_line_hash(source, span, digest, cancel_event)
        return _search_multiline_hash(source, span, digest, cancel_event)
    matches = []
    sv = source.path.suffix.lower() in (".sv", ".svh")
    if old and count == 1 and source.path.suffix.lower() in (".md", ".markdown"):
        return _search_single_line_text(source, old, first, cancel_event)
    label = _sv.match(old) if old and sv else None
    changed = False
    in_comment = False
    directive_continuation = False
    old_directive = _directive.match(old) if old and sv else None
    for n, rows in _windows(source, count):
        if n % 256 == 1 and cancel_event is not None and cancel_event.is_set():
            raise IndexCancelled("Anchor relocation canceled")
        row = rows[0]
        directive_line = False
        if sv:
            row, in_comment = _code(row, in_comment)
            directive = _directive.match(row)
            was_continuation = directive_continuation
            directive_line = was_continuation or bool(directive)
            directive_continuation = directive_line and rows[0].rstrip().endswith('\\')
            # A copied statement inside a macro definition is not the same
            # source location as an ordinary statement or macro invocation.
            allow_directive = bool(old_directive and directive and
                                   old_directive[1] == directive[1] and not was_continuation)
            if directive_line and not allow_directive:
                if label and label[0] in row or n == first and row.strip():
                    changed = True
                continue
        if label and label[0] in row:
            changed = True
        if not label and first == n and row.strip():
            changed = True
        if old and count == 1:
            # Search original text so quoted literals and comments inside an
            # anchor remain intact. The first non-space token must be code,
            # which excludes copies inside comments or strings.
            original = rows[0]
            token = len(old) - len(old.lstrip())
            pos = original.find(old)
            while pos >= 0:
                if (not sv or (token < len(old) and
                        row[pos + token:pos + token + 1] == old[token:token + 1] and
                        _identifier_boundary(row, pos + token, pos + len(old.rstrip())))):
                    matches.append(_span(n, pos+1, n, pos+1+len(old)))
                if len(matches) == 2:
                    break
                pos = original.find(old, pos + 1)
        elif old and count > 1:
            parts = old.split("\n")
            if len(parts) == count and rows[0].endswith(parts[0]) and rows[-1].startswith(parts[-1]):
                pos = len(rows[0]) - len(parts[0])
                token = len(parts[0]) - len(parts[0].lstrip())
                code_start = pos + token
                if (list(rows)[1:-1] == parts[1:-1] and
                        (not sv or not parts[0].strip() or
                         row[code_start:code_start+1] == rows[0][code_start:code_start+1])):
                    matches.append(_span(n, pos+1, n+count-1, len(parts[-1])+1))
                elif n == first and list(rows)[1:-1] == parts[1:-1]:
                    changed = True
        else:
            if sv and not row.strip():
                continue
            text = _extract(rows, span)
            if text and sha256(text.encode()).hexdigest() == digest:
                # Hash the original text, but require its first token to be
                # code. A multiline anchor can otherwise match inside a block
                # comment on a line that also contains real code.
                first_text = rows[0][span["startColumn"]-1:]
                offset = len(first_text) - len(first_text.lstrip())
                column = span["startColumn"] - 1 + offset
                if not sv or not first_text.strip() or row[column:column+1] == first_text[offset:offset+1]:
                    matches.append(_span(n, span["startColumn"], n+count-1, span["endColumn"]))
        if len(matches) >= 2:
            with source.path.open("rb") as stream:
                source.check(stream)
            return _result("ambiguous", matches[:2])
    if matches:
        # A hash alone cannot locate copies at different columns. Without the
        # original text, the scan above only checked the old column, so it
        # cannot establish uniqueness in the new source.
        return _result("resolved" if old else "changed", matches)
    return _result("changed" if changed else "missing")


def relocate_from_baseline(source, anchor, baseline, cancel_event=None):
    """Find exact text in a new source using an explicitly verified old source.

    Results are candidates for review, including occurrences in comments.
    They never update the anchor or authorize a trace.
    """
    import source_index
    if anchor["locator"]["type"] != "range":
        raise ValueError("A range anchor is required")
    snap = anchor["snapshot"]
    if snap["contentHash"] not in (baseline.hash, baseline.lf_hash):
        raise ValueError("Baseline source does not match the anchor snapshot")
    span = snap["span"]
    if not 1 <= span["endLine"] - span["startLine"] + 1 <= PAGE:
        raise ValueError("Unsupported anchor line range")
    needle = baseline.range_text(span["startLine"], span["startColumn"], span["endLine"],
                                 span["endColumn"], max_bytes=65536)
    if not needle or sha256(needle.encode()).hexdigest() != anchor["locator"]["textHash"]:
        raise ValueError("Baseline anchor text does not match its digest")

    def advance(point, text):
        line, column = point
        count = text.count("\n")
        return (line + count, len(text) - text.rfind("\n")) if count else (line, column + len(text))

    candidates = []
    carry, origin = "", (1, 1)

    def consume(chunk):
        nonlocal carry, origin
        data = carry + chunk
        pos = data.find(needle)
        while pos >= 0:
            start = advance(origin, data[:pos])
            end = advance(start, needle)
            candidates.append(_span(*start, *end))
            if len(candidates) >= 16:
                return True
            pos = data.find(needle, pos + 1)
        cut = max(0, len(data) - len(needle) + 1)
        origin = advance(origin, data[:cut])
        carry = data[cut:]
        return False

    truncated = False
    with source.path.open("rb") as raw_stream:
        source.check(raw_stream)
        # Decode incrementally so even a generated line larger than the
        # preview limit can be searched without allocating the whole line.
        stream = TextIOWrapper(raw_stream, encoding="utf8", newline=None)
        while True:
            if cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("Anchor relocation canceled")
            chunk = stream.read(65536)
            if not chunk:
                break
            truncated = consume(chunk)
            if truncated:
                break
        source.check(raw_stream)
        stream.detach()
    return dict(status="ambiguous" if len(candidates) > 1 else "candidate" if candidates else "missing",
                candidates=candidates, truncated=truncated, candidateOnly=True,
                baselineHash=baseline.hash, contentHash=source.hash)


def relocate_batch_from_baseline(source, anchors, baseline, cancel_event=None):
    """Find candidate ranges in one source pass using verified baseline text.

    The bounded trie uses Aho–Corasick failure links. Results are review
    candidates only, including matches in comments. No records are modified.
    """
    import source_index

    if len(anchors) > 4096:
        raise ValueError("Batch exceeds 4096 anchors")
    patterns, ids = {}, set()
    total = 0
    # Reuse the indexed source lease and decoded blocks across anchors.
    # The lease verifies the baseline version before and after the batch.
    with source_index.ValidationReader(baseline) as reader:
        for key, anchor in anchors:
            if cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("Anchor relocation canceled")
            if key in ids or anchor["locator"]["type"] != "range":
                raise ValueError("Duplicate ID or non-range anchor")
            ids.add(key)
            snap = anchor["snapshot"]
            span = snap["span"]
            if snap["contentHash"] not in (baseline.hash, baseline.lf_hash):
                raise ValueError("Baseline source does not match the anchor snapshot")
            if not 1 <= span["endLine"] - span["startLine"] + 1 <= PAGE:
                raise ValueError("Unsupported anchor line range")
            needle = reader.range_text(span["startLine"], span["startColumn"], span["endLine"],
                                       span["endColumn"], max_bytes=65536)
            if not needle or sha256(needle.encode()).hexdigest() != anchor["locator"]["textHash"]:
                raise ValueError("Baseline anchor text does not match its digest")
            if needle not in patterns:
                total += len(needle)
                if total > 262144:
                    raise ValueError("Batch exceeds 262144 distinct pattern characters")
                patterns[needle] = []
            patterns[needle].append(key)
    if not patterns:
        return {}

    edges, fail, terminal = [{}], [0], [None]
    for needle in patterns:
        node = 0
        for char in needle:
            if char not in edges[node]:
                edges[node][char] = len(edges)
                edges.append({})
                fail.append(0)
                terminal.append(None)
            node = edges[node][char]
        terminal[node] = needle
    # Store only the nearest terminal on each failure chain. Copying all
    # suffix outputs into every node grows quadratically for nested patterns.
    nearest = [0] * len(edges)
    queue = deque(edges[0].values())
    for node in queue:
        nearest[node] = node if terminal[node] is not None else 0
    while queue:
        node = queue.popleft()
        for char, child in edges[node].items():
            queue.append(child)
            fallback = fail[node]
            while fallback and char not in edges[fallback]:
                fallback = fail[fallback]
            fail[child] = edges[fallback].get(char, 0)
            nearest[child] = child if terminal[child] is not None else nearest[fail[child]]

    matches = {needle: [] for needle in patterns}
    newline_counts = {needle: needle.count("\n") for needle in patterns}
    # Once a pattern reaches its result limit, skip it on future failure
    # chains. Path compression bounds repeated work on repetitive sources.
    active = nearest.copy()

    def next_terminal(node):
        root = node
        while root and active[root] != root:
            root = active[root]
        while node != root:
            parent = active[node]
            active[node] = root
            node = parent
        return root

    remaining = len(patterns)
    width = max(map(len, patterns))
    line_starts = [0] * width
    starts = re.compile("[" + re.escape("".join(edges[0])) + "]")
    node = offset = line_start = 0
    line = 1
    with source.path.open("rb") as raw:
        source.check(raw)
        stream = TextIOWrapper(raw, encoding="utf8", newline=None)
        try:
            while chunk := stream.read(65536):
                if cancel_event is not None and cancel_event.is_set():
                    raise source_index.IndexCancelled("Anchor relocation canceled")
                i = 0
                while i < len(chunk):
                    if node == 0:
                        # Search in C while no pattern is active. No skipped
                        # character can begin a match or need a ring entry.
                        match = starts.search(chunk, i)
                        stop = match.start() if match else len(chunk)
                        if stop > i:
                            skipped = chunk[i:stop]
                            newline_count = skipped.count("\n")
                            if newline_count:
                                line += newline_count
                                line_start = offset + skipped.rfind("\n") + 1
                            offset += len(skipped)
                            i = stop
                        if not match:
                            break
                    char = chunk[i]
                    i += 1
                    line_starts[offset % width] = line_start
                    while node and char not in edges[node]:
                        node = fail[node]
                    node = edges[node].get(char, 0)
                    offset += 1
                    if char == "\n":
                        line += 1
                        line_start = offset
                    output = next_terminal(nearest[node])
                    while output:
                        needle = terminal[output]
                        start = offset - len(needle)
                        first_line = line - newline_counts[needle]
                        first_col = start - line_starts[start % width] + 1
                        matches[needle].append(_span(first_line, first_col, line, offset - line_start + 1))
                        following = next_terminal(nearest[fail[output]])
                        if len(matches[needle]) == 16:
                            active[output] = following
                            remaining -= 1
                        output = following
                    if not remaining:
                        break
                if not remaining:
                    break
            source.check(raw)
        finally:
            stream.detach()
    return {key: dict(status="ambiguous" if len(matches[needle]) > 1 else
                      "candidate" if matches[needle] else "missing", candidates=list(matches[needle]),
                      truncated=len(matches[needle]) == 16, candidateOnly=True,
                      baselineHash=baseline.hash, contentHash=source.hash)
            for needle, keys in patterns.items() for key in keys}
