"""Bounded static UVM syntax inventory. Macros and runtime behavior are not evaluated."""
from array import array
from bisect import bisect_left, bisect_right
import argparse
from collections import OrderedDict
from operator import itemgetter
import json
import re
import threading

from sael.core.interval_index import IntervalIndex

MAX_BYTES = 8 * 1024**2
MAX_NODES = 30000
LEX = re.compile(rb'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|`[A-Za-z_][A-Za-z0-9_$]*', re.S)
DIRECTIVES = {b"include", b"define", b"undef", b"ifdef", b"ifndef", b"elsif", b"else", b"endif",
              b"timescale", b"default_nettype", b"begin_keywords", b"end_keywords", b"resetall"}
KINDS = {"ClassDeclaration": "class", "TaskDeclaration": "task", "FunctionDeclaration": "function",
         "CovergroupDeclaration": "covergroup", "Coverpoint": "coverpoint",
         "PropertyDeclaration": "property", "SequenceDeclaration": "sequence",
         "InvocationExpression": "call"}
ROLES = {"uvm_component", "uvm_object", "uvm_test", "uvm_env", "uvm_agent", "uvm_driver",
         "uvm_monitor", "uvm_sequencer", "uvm_sequence", "uvm_sequence_item", "uvm_scoreboard",
         "uvm_subscriber", "uvm_reg", "uvm_reg_block"}

_ASSIGNMENTS = {"AssignmentExpression", "NonblockingAssignmentExpression", "Declarator"}
_COMPARISONS = {"EqualityExpression", "InequalityExpression", "CaseEqualityExpression",
                "CaseInequalityExpression", "WildcardEqualityExpression", "WildcardInequalityExpression"}
_REVIEW_NODES = _ASSIGNMENTS | _COMPARISONS | {"InvocationExpression"}
_EXPECTED = {"exp", "expected", "expect", "golden", "pred", "predicted", "reference", "refmodel"}
_OBSERVED = {"act", "actual", "dut", "observed", "observeddata", "received", "measured"}
_IDS = {"id", "tid", "txid", "txnid", "tag", "transactionid"}
_TRIVIA = re.compile(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"', re.S)
_WORDS = re.compile(r'[a-zA-Z][a-zA-Z0-9]*')
_CAMEL = re.compile(r'(?<=[a-z0-9])(?=[A-Z])')
_REF = re.compile(r'[a-zA-Z_$][\w$]*(?:\s*(?:\.\s*[a-zA-Z_$][\w$]*|\[[^][]+\]))*')
_MAX_REVIEW_SITES = 8192


def _review_words(expr):
    return set(_WORDS.findall(_CAMEL.sub(" ", expr).lower()))


def _review_site(node, raw, start, stop):
    """Only inspect parsed operators. Identifier hints are never an equivalence verdict."""
    kind = node.kind.name
    if kind == "Declarator" and node.initializer is None:
        return None
    if kind == "InvocationExpression":
        left = node.left
        if node.arguments is None:
            return None
        right = node.arguments
    elif kind == "Declarator":
        left, right = node.name, node.initializer.expr
    else:
        left, right = node.left, node.right

    def text(part):
        region = part.range if hasattr(part, "range") else part.sourceRange
        a, b = region.start.offset, region.end.offset
        if not start <= a < b <= stop:
            return ""
        return " ".join(_TRIVIA.sub(lambda m: '"…"' if m[0][0] == '"' else ' ',
                                    raw[a:b].decode("utf-8", errors="replace")).split())

    lhs, rhs = text(left), text(right)
    if not lhs or not rhs:
        return None
    if kind == "InvocationExpression":
        receiver, _, method = lhs.rpartition(".")
        if method not in ("compare", "do_compare", "check_match", "predict", "get_transaction_id",
                          "get_sequence_id", "push_back", "push_front", "pop_front", "pop_back", "size"):
            return None
        if method.startswith(("push_", "pop_")) or method == "size":
            if not _review_words(receiver) & (_EXPECTED | _OBSERVED | {"pending", "outstanding", "unmatched"}):
                return None
            category = "pending"
        elif method.startswith("get_"):
            category = "identity"
        elif method == "predict":
            category = "prediction"
        else:
            category = "comparison"
        return dict(kind=category, text=(lhs + rhs)[:256], operator=method)
    # An array subscript such as data[expected.id] does not assign to expected.
    target = _review_words(re.sub(r'\[[^][]*\]', '', lhs))
    source = _review_words(rhs)
    operator = "=" if kind == "Declarator" else node.operatorToken.valueText
    if kind in _ASSIGNMENTS:
        if not target & _EXPECTED:
            return None
        category = "prediction"
        if source & _OBSERVED:
            category = "actual_copy" if _REF.fullmatch(rhs) else "actual_dependency"
    elif (target | source) & _IDS:
        category = "identity"
    elif (target | source) & (_EXPECTED | _OBSERVED):
        category = "comparison"
    else:
        return None
    return dict(kind=category, text=(lhs + " " + operator + " " + rhs)[:256], operator=operator)


def mask(raw):
    """Blank directives and macro invocations while preserving UTF-8 byte offsets."""
    masked = bytearray(raw)
    macros, conditional, pos = [], False, 0
    def blank(a, b):
        for i in range(a, b):
            if masked[i] not in (10, 13):
                masked[i] = 32
    while match := LEX.search(raw, pos):
        pos = match.end()
        if raw[match.start()] != 96:
            continue
        name = raw[match.start()+1:match.end()]
        end = match.end()
        if name in DIRECTIVES:
            while True:
                newline = raw.find(b"\n", end)
                if newline < 0:
                    end = len(raw)
                    break
                end = newline + 1
                tail = newline - 1 if newline and raw[newline-1] == 13 else newline
                if not tail or raw[tail-1] != 92:
                    break
            conditional |= name in {b"ifdef", b"ifndef", b"elsif", b"else", b"endif"}
            blank(match.start(), end)
            pos = end
            continue
        cursor = end
        while cursor < len(raw) and raw[cursor] in b" \t":
            cursor += 1
        if cursor < len(raw) and raw[cursor] == 40:
            depth, i, quoted, escaped = 1, cursor + 1, False, False
            while i < len(raw) and depth:
                char = raw[i]
                if escaped:
                    escaped = False
                elif char == 92:
                    escaped = True
                elif char == 34:
                    quoted = not quoted
                elif not quoted:
                    depth += (char == 40) - (char == 41)
                i += 1
                if i - cursor > 65536:
                    raise ValueError("Macro invocation exceeds limit")
            if depth:
                raise ValueError("Unterminated macro invocation")
            end = i
        macros.append((match.start(), end, name.decode("ascii")))
        blank(match.start(), end)
        pos = end
    return bytes(masked), macros, conditional


def inspect(source):
    if source.stamp[2] > MAX_BYTES:
        raise ValueError("UVM source exceeds 8 MiB")
    with source.path.open("rb") as stream:
        source.check(stream)
        raw = stream.read(min(source.stamp[2] + 1, MAX_BYTES + 1))
        source.check(stream)
    if len(raw) > MAX_BYTES:
        raise ValueError("UVM source exceeds 8 MiB")
    masked, macros, conditional = mask(raw)
    import pyslang as slang
    tree = slang.syntax.SyntaxTree.fromText(masked.decode("utf-8-sig") if not masked.startswith(b"\xef\xbb\xbf") else
                                          ("   " + masked[3:].decode("utf-8")))
    starts = array("Q", [0])
    starts.extend(m.end() for m in re.finditer(b"\n", raw))
    continuation = array("I", (m.start() for m in re.finditer(rb"[\x80-\xbf]", raw)))
    def point(offset):
        line = bisect_right(starts, offset) - 1
        first = starts[line]
        extra = bisect_left(continuation, offset) - bisect_left(continuation, first)
        return line + 1, offset - first - extra + 1
    def span(a, b):
        l, c = point(a)
        el, ec = point(b)
        return dict(startLine=l, startColumn=c, endLine=el, endColumn=ec)
    def token_name(value):
        if value is None:
            return ""
        if hasattr(value, "valueText"):
            return value.valueText
        return str(value).strip()
    def scope(node):
        names, parent = [], node.parent
        while parent is not None:
            kind = parent.kind.name
            if kind == "ClassDeclaration":
                names.append(token_name(parent.name))
            elif kind == "CovergroupDeclaration":
                names.append(token_name(parent.name))
            elif kind in ("TaskDeclaration", "FunctionDeclaration"):
                names.append(token_name(parent.prototype.name))
            elif kind == "PackageDeclaration":
                names.append(token_name(parent.header.name))
            parent = parent.parent
        return ".".join(reversed(names))
    rows, classes, class_ranges = [], {}, []
    methods, review_sites, site_count = [], {}, 0
    def visit(node):
        nonlocal site_count
        if not isinstance(node, slang.syntax.SyntaxNode):
            return
        syntax = node.kind.name
        if syntax not in KINDS and (not methods or syntax not in _REVIEW_NODES):
            return
        region = node.sourceRange
        a, b = region.start.offset, region.end.offset
        if not 0 <= a < b <= len(raw):
            return
        while methods and a >= methods[-1][1]:
            methods.pop()
        if methods and syntax in _REVIEW_NODES and b <= methods[-1][1]:
            owner = methods[-1][0]
            if site_count >= _MAX_REVIEW_SITES or b - a > 2048:
                owner["reviewLimited"] = True
            elif site := _review_site(node, masked, a, b):
                site["span"] = span(a, b)
                sites = review_sites.setdefault(id(owner), [])
                nested = (syntax == "InvocationExpression" and site["kind"] == "prediction"
                          and sites and sites[-1]["kind"] in {"prediction", "actual_dependency"}
                          and _point(site["span"], True) <= _point(sites[-1]["span"], True))
                if not nested:
                    sites.append(site)
                    site_count += 1
        if syntax not in KINDS:
            return
        kind = KINDS[syntax]
        if len(rows) >= MAX_NODES:
            raise ValueError("UVM node budget exceeded")
        row = dict(kind=kind, scope=scope(node), span=span(a, b))
        if kind == "class":
            row["name"] = token_name(node.name)
            base = str(node.extendsClause.baseName).strip() if node.extendsClause else ""
            row["base"] = base.split("#", 1)[0].strip()
            classes[row["scope"] + "." + row["name"]] = row
            class_ranges.append((a, b, ".".join(filter(None, (row["scope"], row["name"])))))
        elif kind in ("task", "function"):
            row["name"] = token_name(node.prototype.name)
            methods.append((row, b))
        elif kind in ("covergroup", "property", "sequence"):
            row["name"] = token_name(getattr(node, "name", None))
        elif kind == "coverpoint":
            # The declaration's sourceRange can cover only the semicolon in slang.
            # Navigate to the expression, whose range identifies the observed signal.
            expression = node.expr.sourceRange
            ea, eb = expression.start.offset, expression.end.offset
            if 0 <= ea < eb <= len(raw):
                row["span"] = span(ea, eb)
            row["name"] = str(node.expr).strip()[:256]
            label = str(node.label).strip().rstrip(":").strip() if node.label else ""
            if label:
                row["label"] = label
        else:
            row["name"] = str(node.left).strip()[:256]
            row["callArguments"] = str(node.arguments).strip()[:256]
            name = row["name"].split(".")[-1].split("::")[-1]
            row["category"] = ("config" if "uvm_config_db" in row["name"] or "uvm_resource_db" in row["name"]
                               else "phase" if name.endswith("_phase")
                               else "sequence" if name in {"start_item", "finish_item", "start", "get_next_item", "item_done"}
                               else "analysis" if name in {"write", "connect", "get", "set"}
                               else "factory" if name in {"create", "set_type_override", "set_inst_override",
                                                         "set_type_override_by_type", "set_inst_override_by_type"}
                               else "call")
            # Slang represents the inline constraint outside the invocation.
            # Extend only randomize calls, not array methods using "with".
            parent = node.parent
            if (name == "randomize" and parent is not None
                    and parent.kind.name == "ArrayOrRandomizeMethodExpression"
                    and parent.constraints is not None):
                stop = parent.sourceRange.end.offset
                if b < stop <= len(raw):
                    row["span"] = span(a, stop)
                    row["category"] = "inline_constraint"
                    # Bound the preview independently of the full source span.
                    suffix = masked[b:min(stop, b + 1024)].decode("utf-8", errors="ignore").strip()
                    text = row["callArguments"] + " " + suffix
                    row["callArguments"] = text[:255] + "…" if len(text) > 256 or stop-b > 1024 else text
            elif name in ("constraint_mode", "rand_mode"):
                row["category"] = "constraint_control"
        rows.append(row)
    tree.root.visit(visit)
    class_ranges.sort()
    active, class_index = [], 0
    for a, b, name in macros:
        while class_index < len(class_ranges) and class_ranges[class_index][0] <= a:
            entry = class_ranges[class_index]
            while active and active[-1][1] <= entry[0]:
                active.pop()
            active.append(entry)
            class_index += 1
        while active and active[-1][1] <= a:
            active.pop()
        if len(rows) >= MAX_NODES:
            raise ValueError("UVM node budget exceeded")
        args = raw[a+1+len(name):b].decode("utf-8").strip()
        rows.append(dict(kind="macro", name=name, scope=active[-1][2] if active else "", span=span(a, b),
                         arguments=args[:256],
                         category="registration" if name.endswith(("_utils", "_utils_begin")) else "unexpanded"))
    # Resolve only unique local class names. Package imports and factory dispatch
    # remain unknown unless the declaration itself supplies the base.
    by_name = {}
    for row in classes.values():
        by_name.setdefault(row["name"], []).append(row)
    for row in classes.values():
        base, seen = row["base"].split("::")[-1], set()
        while base and base not in seen:
            if base in ROLES:
                row["role"] = base
                break
            seen.add(base)
            candidates = by_name.get(base, [])
            if len(candidates) != 1:
                break
            base = candidates[0]["base"].split("::")[-1]
    rows.sort(key=lambda r: (r["span"]["startLine"], r["span"]["startColumn"]))
    result = SyntaxResult(dict(items=rows, conditional=conditional, parseDiagnostics=len(tree.diagnostics),
                               level="syntax_only", macrosExpanded=False))
    # Keep method expressions out of the full file inventory and global search.
    # Reuse the interval index when a reviewer selects a small anchor in a long task.
    result.review_sites = {key: SyntaxResult(dict(items=items)) if len(items) > 24 else dict(items=items)
                           for key, items in review_sites.items()}
    return result


def _point(span, end=False):
    prefix = "end" if end else "start"
    return span[prefix + "Line"], span[prefix + "Column"]


class SyntaxResult(dict):
    """Keep derived indexes out of JSON and expire them with the source job."""
    def __init__(self, result):
        super().__init__(result)
        self.review_sites = getattr(result, "review_sites", {})
        self.ranges = OrderedDict()
        self.lock = threading.Lock()
        self.declarations = None
        self.intervals = None
        self.searches = OrderedDict()
        self.search_lock = threading.Lock()

    def _build_intervals(self):
        ordered = []
        for row in self["items"]:
            span = row["span"]
            start, end = _point(span), _point(span, True)
            # Preserve parser order and exact overlap semantics for recovery
            # nodes that do not have a normal, nonempty source interval.
            if end <= start or (ordered and start < ordered[-1][0]):
                return None
            ordered.append((start, end, row))
        return IntervalIndex(ordered)

    def range_window(self, start, end):
        key = start, end
        with self.lock:
            if key in self.ranges:
                self.ranges.move_to_end(key)
                return self.ranges[key]
            if self.intervals is None:
                self.intervals = self._build_intervals() or False
            index = self.intervals
        if not index:
            prefix = [row for row in self["items"] if _point(row["span"]) < end
                      and start < _point(row["span"], True)]
            window = prefix, 0, 0
        else:
            # Rows starting inside the selection are one contiguous slice.
            # Only enclosing syntax needs an overlap query, even on a huge
            # selection. Equal starts belong exclusively to the slice.
            first = bisect_left(index.rows, start, key=itemgetter(0))
            stop = bisect_left(index.rows, end, lo=first, key=itemgetter(0))
            prefix = []
            if first:
                for begin, _, row in index.overlap(start, end):
                    if begin >= start:
                        break
                    prefix.append(row)
            window = prefix, first, stop
        with self.lock:
            self.ranges[key] = window
            while len(self.ranges) > 8:
                self.ranges.popitem(last=False)
        return window


def syntax_range(result, span, offset, cap):
    start, end = _point(span), _point(span, True)
    if end <= start:
        raise ValueError("Invalid anchor span")
    if isinstance(result, SyntaxResult):
        prefix, first, stop = result.range_window(start, end)
        total = len(prefix) + stop - first
        page = prefix[offset:offset+cap]
        begin = first + max(0, offset - len(prefix))
        if len(page) < cap and begin < stop:
            page.extend(result["items"][begin:min(stop, begin + cap - len(page))])
        return page, total
    matches = [row for row in result["items"]
               if _point(row["span"]) < end and start < _point(row["span"], True)]
    return matches[offset:offset+cap], len(matches)


def anchor_evidence(result, anchor_span, limit=40, *, offset=0, site_offset=0):
    """Select syntax intersecting a registered anchor; enclosing classes supply static context."""
    if type(offset) is not int or not 0 <= offset <= MAX_NODES:
        raise ValueError("Invalid anchor offset")
    if type(site_offset) is not int or not 0 <= site_offset <= _MAX_REVIEW_SITES:
        raise ValueError("Invalid review site offset")
    cap = max(1, min(100, limit))
    rows, total = syntax_range(result, anchor_span, offset, cap)
    indexes = getattr(result, "review_sites", {})
    if indexes:
        for i, row in enumerate(rows):
            index = indexes.get(id(row))
            if index is None:
                continue
            sites, count = syntax_range(index, anchor_span, site_offset, 24)
            rows[i] = dict(row, reviewSites=sites, reviewSiteCount=count, reviewSiteOffset=site_offset)
    return dict(items=rows, total=total, truncated=total > offset+cap,
                offset=offset, nextOffset=offset+cap if total > offset+cap else None,
                previousOffset=max(0, offset-cap) if offset else None,
                level="syntax_only", conditional=result["conditional"],
                parseDiagnostics=result["parseDiagnostics"], macrosExpanded=False)


def syntax_page(result, offset, size, fields, search, kind=None):
    """Cache only matching ordinals, scoped to this immutable parser job."""
    rows = result["items"]
    term = search.casefold()
    if not term and not kind:
        return rows[offset:offset+size], len(rows)

    def matches(source):
        for index in source:
            row = rows[index]
            if kind and row["kind"] != kind:
                continue
            if not term or term in " ".join(str(row.get(field, "")) for field in fields).casefold():
                yield index

    if not isinstance(result, SyntaxResult):
        positions = array("I", matches(range(len(rows))))
    else:
        key = fields, kind, term
        with result.search_lock:
            positions = result.searches.get(key)
            if positions is not None:
                result.searches.move_to_end(key)
            else:
                # A narrower substring or a new kind filter can only remove
                # candidates. Never reuse a kind-specific set for all kinds.
                source = range(len(rows))
                for (columns, prior_kind, prior_term), prior in result.searches.items():
                    if (columns == fields and (not prior_kind or prior_kind == kind)
                            and prior_term in term and len(prior) < len(source)):
                        source = prior
                positions = array("I", matches(source))
                result.searches[key] = positions
                # At MAX_NODES, eight 32-bit ordinal lists use under 1 MiB.
                if len(result.searches) > 8:
                    result.searches.popitem(last=False)
    return [rows[index] for index in positions[offset:offset+size]], len(positions)


def page(result, offset=0, kind=None, search=""):
    if (not 0 <= offset <= MAX_NODES or len(search) > 256
            or kind and kind not in {*KINDS.values(), "macro"}):
        raise ValueError("Invalid UVM page")
    items, total = syntax_page(result, offset, 100,
        ("name", "scope", "role", "category", "base", "callArguments", "arguments"), search, kind)
    return dict(**{k: v for k, v in result.items() if k != "items"}, items=items,
                total=total, nextOffset=offset+100 if offset+100 < total else None)


class Jobs:
    def __init__(self, inspect_fn=inspect):
        self.lock = threading.Lock()
        self.entries = OrderedDict()
        self.inspect_fn = inspect_fn

    def start(self, source):
        with self.lock:
            key = source.hash
            if key in self.entries:
                self.entries.move_to_end(key)
                return self.entries[key]
            if any(e["state"] == "running" for e in self.entries.values()):
                return dict(state="busy")
            entry = dict(state="running")
            self.entries[key] = entry
            while len(self.entries) > 3:
                self.entries.popitem(last=False)
            def worker():
                try:
                    result = self.inspect_fn(source)
                    update = dict(state="ready", result=SyntaxResult(result) if isinstance(result, dict) else result)
                except Exception as exc:
                    update = dict(state="failed", message=str(exc)[:256])
                with self.lock:
                    entry.update(update)
            threading.Thread(target=worker, daemon=True, name="sael-uvm-index").start()
            return entry


jobs = Jobs()


def main():
    import model_loader
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--profile")
    parser.add_argument("--artifact", required=True)
    parser.add_argument("--offset", type=int, default=0)
    args = parser.parse_args()
    model = model_loader.load(args.project, args.profile)
    source = model.sources.get(args.artifact)
    if not source:
        parser.error("Registered artifact required")
    print(json.dumps(page(inspect(source), args.offset), ensure_ascii=True))


if __name__ == "__main__":
    main()
