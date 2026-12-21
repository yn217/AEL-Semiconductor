"""Range anchors. Columns count Unicode scalars from one, end exclusive.

This is a lexical source map, not an HDL parser. Only unchanged snapshots
can use a stored span directly. Explicit relocation searches the file once
per request; do not run it in a listing or rendering loop.
"""
from collections import OrderedDict, deque
from hashlib import sha256
import re
from threading import Lock

from source_index import LIMIT, PAGE


_known = OrderedDict()
_lock = Lock()
_sv = re.compile(
    r"(?P<module>module\s+\w+)|(?P<assign>assign\s+[\w$]+\s*=)|"
    r"(?P<assert>[\w$]+\s*:\s*assert\s+property)|"
    r"(?P<always>always(?:_ff|_comb|_latch)?)\b|(?P<if>if\s*\()|"
    r"(?P<signal>(?:logic|wire|reg)\b[^;]*)|(?P<update>\w+\s*<=)"
)
_strings_comments = re.compile(r'"(?:\\.|[^"\\])*"|//.*|/\*.*?\*/|/\*.*$')


def _code(text, in_comment=False):
    """Mask comments and quoted strings without changing column numbers."""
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
    in_comment = False
    for n, text in enumerate(source.read(first, size), first):
        if md:
            if text.strip().startswith("|"):
                for cell in re.finditer(r"(?<=\|)(?:\\\||[^|])+(?=\|)", text):
                    value = cell[0].strip()
                    if value:
                        start = cell.start() + len(cell[0]) - len(cell[0].lstrip())
                        yield "cell", _span(n, start + 1, n, start + len(value) + 1)
            else:
                for sentence in re.finditer(r"[^\s。！？][^。！？]*[。！？]?", text):
                    yield "sentence", _span(n, sentence.start()+1, n, sentence.end()+1)
        else:
            code, in_comment = _code(text, in_comment)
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
                raise ValueError("Anchor window exceeds 1 MiB")
            rows.append(raw.removesuffix(b"\n").removesuffix(b"\r").decode("utf8"))
            if len(rows) == count:
                yield n - count + 1, rows
                rows.popleft()
                total -= sizes.popleft()
        source.check(stream)


def resolve(source, anchor, search=True):
    """Return an internal status. 'changed' never authorizes an automatic jump."""
    if anchor["locator"]["type"] != "range":
        return _result("unsupported")
    snapshot = anchor["snapshot"]
    span = snapshot["span"]
    digest = anchor["locator"]["textHash"]
    first = span["startLine"]
    count = span["endLine"] - first + 1
    if count < 1 or count > PAGE or first < 1:
        return _result("unsupported")
    if snapshot["contentHash"] in (source.hash, source.lf_hash):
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
    matches = []
    sv = source.path.suffix.lower() in (".sv", ".svh")
    label = _sv.match(old) if old and sv else None
    changed = False
    in_comment = False
    for n, rows in _windows(source, count):
        row = rows[0]
        if sv:
            row, in_comment = _code(row, in_comment)
        if label and label[0] in row:
            changed = True
        if not label and first == n and row.strip():
            changed = True
        if old and count == 1:
            pos = row.find(old)
            while pos >= 0:
                matches.append(_span(n, pos+1, n, pos+1+len(old)))
                if len(matches) == 2:
                    break
                pos = row.find(old, pos + 1)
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
        return _result("resolved", matches)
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
    carry, origin, parts, size = "", (1, 1), [], 0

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
    with source.path.open("rb") as stream:
        source.check(stream)
        for _ in range(source.lines):
            if cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("Anchor relocation canceled")
            raw = stream.readline(LIMIT + 1)
            if len(raw) > LIMIT:
                raise ValueError("Source line exceeds 1 MiB")
            text = raw.removesuffix(b"\n").removesuffix(b"\r").decode("utf8")
            if raw.endswith(b"\n"):
                text += "\n"
            parts.append(text)
            size += len(text)
            if size >= 262144:
                truncated = consume("".join(parts))
                parts, size = [], 0
                if truncated:
                    break
        if not truncated and parts:
            truncated = consume("".join(parts))
        source.check(stream)
    return dict(status="ambiguous" if len(candidates) > 1 else "candidate" if candidates else "missing",
                candidates=candidates, truncated=truncated, candidateOnly=True,
                baselineHash=baseline.hash, contentHash=source.hash)
