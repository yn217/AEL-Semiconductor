"""Static SVA syntax inspection with original source spans."""

from sael.project.resources import RESOURCE_ROOT
from array import array
from bisect import bisect_left, bisect_right
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re

from uvm_adapter import Jobs, MAX_BYTES, mask

ASSERTIONS = {"AssertPropertyStatement": "assert", "AssumePropertyStatement": "assume",
              "CoverPropertyStatement": "cover", "RestrictPropertyStatement": "restrict"}
TEMPORAL = {"DelayedSequenceExpr", "DelayedSequenceElement", "SequenceRepetition",
            "ConsecutiveRepetition", "NonconsecutiveRepetition", "GotoRepetition",
            "FirstMatchSequenceExpr", "ThroughoutSequenceExpr", "WithinSequenceExpr",
            "IntersectSequenceExpr"}
SAMPLED = {"$past", "$rose", "$fell", "$stable", "$changed", "$sampled", "$countones"}
MAX_ITEMS = 10000


@dataclass(frozen=True)
class ModuleRequest:
    model: object
    artifact: str
    line: int

    @property
    def hash(self):
        return (self.model.snapshot_id, self.artifact, self.line)


def inspect_request(request):
    if not isinstance(request, ModuleRequest):
        return inspect(request)
    source = request.model.sources[request.artifact]
    from sv_adapter import _unit_module_name
    _, ordered = request.model.sv_named_units(request.artifact)
    stop = bisect_right(ordered, request.line, key=lambda unit: unit[2])
    nearest = ordered[stop-1][2] if stop else 0
    first = bisect_left(ordered, nearest, key=lambda unit: unit[2])
    matches = [unit for unit in ordered[first:stop]
               if request.line <= source.coordinate_at_byte(unit[1])[0]]
    if len(matches) != 1:
        raise ValueError('Select a line within one indexed design unit')
    start, end, line, column = matches[0]
    if end - start > MAX_BYTES:
        raise ValueError('Selected module exceeds the 8 MiB SVA analysis budget')
    with source.path.open('rb') as stream:
        source.check(stream)
        name = _unit_module_name(stream, start, end, all_kinds=True)
        stream.seek(start)
        raw = stream.read(end - start)
        source.check(stream)
    if len(raw) != end - start:
        raise ValueError('Incomplete module read')
    result = inspect_bytes(raw, line, column)
    kind = re.match(rb'[A-Za-z]+', raw).group().decode('ascii')
    result['scope'] = dict(kind=kind, name=name, startLine=line,
                           endLine=source.coordinate_at_byte(end)[0])
    return result


def inspect(source):
    if source.stamp[2] > MAX_BYTES:
        raise ValueError("SVA source exceeds 8 MiB; select a line within an indexed design unit")
    with source.path.open("rb") as stream:
        source.check(stream)
        raw = stream.read(source.stamp[2] + 1)
        source.check(stream)
    return inspect_bytes(raw)


def inspect_bytes(raw, base_line=1, base_column=1):
    masked, macros, conditional = mask(raw)
    if masked.startswith(b"\xef\xbb\xbf"):
        masked = b"   " + masked[3:]
    import pyslang as slang
    tree = slang.syntax.SyntaxTree.fromText(masked.decode("utf-8"))
    starts = array("I", [0])
    starts.extend(m.end() for m in re.finditer(b"\n", raw))
    continuation = array("I", (m.start() for m in re.finditer(rb"[\x80-\xbf]", raw)))
    def point(offset):
        line = bisect_right(starts, offset) - 1
        first = starts[line]
        column = offset-first-(bisect_left(continuation, offset)-bisect_left(continuation, first))+1
        return line+base_line, column + (base_column-1 if line == 0 else 0)
    def part(node):
        if node is None:
            return None
        region = node.sourceRange
        a, b = region.start.offset, region.end.offset
        if not 0 <= a < b <= len(raw):
            return None
        while a < b and raw[a] in b" \t\r\n":
            a += 1
        while b > a and raw[b-1] in b" \t\r\n":
            b -= 1
        if a == b:
            return None
        l, c = point(a)
        el, ec = point(b)
        text = raw[a:min(b, a+512)].decode("utf-8", errors="ignore")
        return dict(span=dict(startLine=l, startColumn=c, endLine=el, endColumn=ec),
                    text=text, truncated=b-a > 512)
    def scope(node):
        names, parent = [], node.parent
        while parent is not None:
            kind = parent.kind.name
            if kind in ("ModuleDeclaration", "PackageDeclaration",
                        "InterfaceDeclaration", "ProgramDeclaration"):
                names.append(parent.header.name.valueText)
            elif kind in ("ClassDeclaration", "CheckerDeclaration"):
                names.append(parent.name.valueText)
            parent = parent.parent
        return ".".join(reversed(names))
    def components(spec):
        if spec is None:
            return {}
        result = {}
        for key, node in (("clock", spec.clocking), ("disable", spec.disable)):
            value = part(node)
            if value:
                result[key] = value
        expr = spec.expr
        if expr is None:
            return result
        if expr.kind.name == "ImplicationPropertyExpr":
            result.update(implication=expr.op.valueText, antecedent=part(expr.left), consequent=part(expr.right))
        else:
            result["expression"] = part(expr)
        temporal = []
        def visit(node):
            if not isinstance(node, slang.syntax.SyntaxNode) or len(temporal) >= 16:
                return
            kind = node.kind.name
            sampled = kind == "InvocationExpression" and str(node.left).strip() in SAMPLED
            if kind in TEMPORAL or "Repetition" in kind or sampled:
                value = part(node)
                if value:
                    temporal.append(dict(kind=kind, **value))
        spec.visit(visit)
        if temporal:
            result["temporal"] = temporal
        return result
    rows, declarations, references = [], {}, []
    def visit(node):
        if not isinstance(node, slang.syntax.SyntaxNode):
            return
        kind = node.kind.name
        if kind == "BindDirective":
            if len(rows) >= MAX_ITEMS:
                raise ValueError("SVA item budget exceeded")
            whole = part(node)
            if whole:
                rows.append(dict(kind="bind", scope=scope(node), span=whole["span"], name="",
                                 components=dict(target=part(node.target),
                                                 instantiation=part(node.instantiation))))
            return
        if kind != "PropertyDeclaration" and kind not in ASSERTIONS:
            return
        if len(rows) >= MAX_ITEMS:
            raise ValueError("SVA item budget exceeded")
        whole = part(node)
        if not whole:
            return
        spec = node.propertySpec
        row = dict(kind="property" if kind == "PropertyDeclaration" else ASSERTIONS[kind],
                   scope=scope(node), span=whole["span"], components=components(spec))
        if kind == "PropertyDeclaration":
            row["name"] = node.name.valueText
            declarations.setdefault((row["scope"], row["name"]), []).append(row)
        else:
            row["name"] = str(node.label).strip().rstrip(":") if node.label else ""
            expr = row["components"].get("expression")
            if expr and not expr["truncated"] and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", expr["text"]):
                references.append((row, expr["text"]))
        rows.append(row)
    tree.root.visit(visit)
    for row, name in references:
        found = declarations.get((row["scope"], name), [])
        row["reference"] = dict(name=name, status="local_declaration" if len(found) == 1 else "unresolved")
        if len(found) == 1:
            row["reference"]["span"] = found[0]["span"]
    rows.sort(key=lambda r: (r["span"]["startLine"], r["span"]["startColumn"]))
    from sael.parsers.sva_assertion import interpret
    for row in rows:
        row["timingAnalysis"] = interpret(row)
    return dict(items=rows, conditional=conditional, unexpandedMacros=len(macros),
                parseDiagnostics=len(tree.diagnostics), level="syntax_only")


def _with_references(result, rows):
    """Expose a uniquely resolved local declaration separately from assertion syntax.

    This does not elaborate the assertion or merge clocking/disable semantics.
    """
    declarations = {(r["scope"], r["name"], r["span"]["startLine"], r["span"]["startColumn"]): r
                    for r in result["items"] if r["kind"] == "property"}
    out = []
    for row in rows:
        ref = row.get("reference") or {}
        span = ref.get("span")
        declaration = (declarations.get((row["scope"], ref.get("name"), span["startLine"], span["startColumn"]))
                       if ref.get("status") == "local_declaration" and span else None)
        if declaration:
            row = dict(row, referencedProperty={k: declaration[k] for k in ("name", "span", "components")})
        out.append(row)
    return out


def page(result, offset=0, search=""):
    if not 0 <= offset <= MAX_ITEMS or len(search) > 256:
        raise ValueError("Invalid SVA page")
    term = search.casefold()
    items = [r for r in result["items"] if not term or
             term in (r["kind"] + " " + r["name"] + " " + r["scope"]).casefold()]
    return dict(**{k: v for k, v in result.items() if k != "items"},
                items=_with_references(result, items[offset:offset+50]),
                total=len(items), nextOffset=offset+50 if offset+50 < len(items) else None)


def anchor_evidence(result, span, limit=30, *, offset=0):
    """Return overlapping SVA syntax without asserting semantic or runtime success."""
    def point(s, end=False):
        prefix = "end" if end else "start"
        return s[prefix + "Line"], s[prefix + "Column"]
    start, end = point(span), point(span, True)
    if end <= start:
        raise ValueError("Invalid anchor span")
    if type(offset) is not int or not 0 <= offset <= 99999:
        raise ValueError("Invalid anchor offset")
    cap = max(1, min(50, limit))
    matches, total = [], 0
    for row in result["items"]:
        if point(row["span"]) < end and start < point(row["span"], True):
            if offset <= total < offset+cap:
                matches.append(row)
            total += 1
    return dict(items=_with_references(result, matches), total=total, truncated=total > offset+cap,
                offset=offset, nextOffset=offset+cap if total > offset+cap else None,
                previousOffset=max(0, offset-cap) if offset else None,
                level="syntax_only", conditional=result["conditional"],
                parseDiagnostics=result["parseDiagnostics"], unexpandedMacros=result["unexpandedMacros"])


def evidence_for_span(span, evidences, snapshot_id, profile_id, source_id=None):
    """Reverse lookup: evidence whose sourceSpan overlaps the given source span.
    Other snapshot/profile, DEMO evidence and evidence without a valid span are excluded, never guessed."""
    def key(s, which):
        return (s[which + "Line"], s[which + "Column"])

    def valid(s):
        try:
            return key(s, "start") <= key(s, "end")
        except (KeyError, TypeError):
            return False
    if not valid(span):
        return []
    return [e for e in evidences
            if e.get("snapshotId") == snapshot_id and e.get("profileId") == profile_id
            and (source_id is None or e.get("sourceId") == source_id)
            and e.get("demo") is not True and e.get("status") != "not_run"
            and isinstance(e.get("sourceSpan"), dict) and valid(e["sourceSpan"])
            and key(e["sourceSpan"], "start") <= key(span, "end") and key(span, "start") <= key(e["sourceSpan"], "end")]


CANDIDATE_SCHEMA = (RESOURCE_ROOT / "contracts") / "schemas" / "sva-assertion-candidate.schema.json"
COUNTS = ("attemptCount", "nonvacuousPassCount", "vacuousCount", "failCount", "disabledCount", "pendingCount")


def validate_candidate(value):
    """Return error strings for a docs/59 9.1 candidate; empty means valid."""
    from jsonschema import Draft202012Validator
    schema = json.loads(CANDIDATE_SCHEMA.read_text(encoding="utf-8"))
    errors = [e.message for e in Draft202012Validator(schema).iter_errors(value)]
    if errors:
        return errors
    for span in value.get("sourceSpans", ()):
        if (span["endLine"], span["endColumn"]) < (span["startLine"], span["startColumn"]):
            errors.append("sourceSpans: end before start")
    rng = value.get("delayRange")
    if rng and rng["max"] is not None and rng["max"] < rng["min"]:
        errors.append("delayRange: max < min")
    return errors


def attempt_statistics(summary):
    """Absent or null statistics stay None (unknown), never 0."""
    return {k: summary.get(k) for k in COUNTS}


jobs = Jobs(inspect_request)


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
