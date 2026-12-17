"""Static SVA syntax inspection with original source spans."""
from array import array
from bisect import bisect_left, bisect_right
import argparse
import json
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


def inspect(source):
    if source.stamp[2] > MAX_BYTES:
        raise ValueError("SVA source exceeds 8 MiB")
    with source.path.open("rb") as stream:
        source.check(stream)
        raw = stream.read(source.stamp[2] + 1)
        source.check(stream)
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
        return line+1, offset-first-(bisect_left(continuation, offset)-bisect_left(continuation, first))+1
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
            if kind in ("ModuleDeclaration", "PackageDeclaration"):
                names.append(parent.header.name.valueText)
            elif kind == "ClassDeclaration":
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
        expr.visit(visit)
        if temporal:
            result["temporal"] = temporal
        return result
    rows, declarations, references = [], {}, []
    def visit(node):
        if not isinstance(node, slang.syntax.SyntaxNode):
            return
        kind = node.kind.name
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
    return dict(items=rows, conditional=conditional, unexpandedMacros=len(macros),
                parseDiagnostics=len(tree.diagnostics), level="syntax_only")


def page(result, offset=0, search=""):
    if not 0 <= offset <= MAX_ITEMS or len(search) > 256:
        raise ValueError("Invalid SVA page")
    term = search.casefold()
    items = [r for r in result["items"] if not term or
             term in (r["kind"] + " " + r["name"] + " " + r["scope"]).casefold()]
    return dict(**{k: v for k, v in result.items() if k != "items"}, items=items[offset:offset+50],
                total=len(items), nextOffset=offset+50 if offset+50 < len(items) else None)


jobs = Jobs(inspect)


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
