"""Check the manually specified REQ-FIFO-003 leaf ranges against current files.

This is a lexical trace audit. SVA candidates are checked separately because
the fixture has no direct leaf-to-SVA trace. It cannot establish functional
correctness, simulation coverage, or independent human approval.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "examples/sync_fifo"

# Independently transcribed from the specification and source, not from anchors.
SOURCES = {
    "ART-SPEC": ("specs/fifo.md", "spec"),
    "ART-RTL": ("rtl/sync_fifo.sv", "rtl"),
    "ART-SVA": ("verif/fifo_sva.sv", "sva"),
}
RANGES = {
    "ANC-SPEC-003-A": ("ART-SPEC", "pre[n]でfullの場合、wr_enが1でもwriteを受理しない。"),
    "ANC-SPEC-003-B": ("ART-SPEC", "未受理writeではwrite pointerを更新せず"),
    "ANC-SPEC-003-C": ("ART-SPEC", "格納済みmemoryに書き込まない（reset edgeを除く）。"),
    "ANC-RTL-WR-ACCEPT": ("ART-RTL", "assign wr_accept = rst_n && wr_en && !full;"),
    "ANC-RTL-WR-GUARD": ("ART-RTL", "end else if (wr_accept) begin"),
    "ANC-RTL-WR-PTR": ("ART-RTL", "wr_ptr <= next_ptr(wr_ptr);"),
    "ANC-RTL-WR-MEM": ("ART-RTL", "mem[wr_ptr] <= wr_data;"),
    "ANC-SVA-A-FULL-REJECT": ("ART-SVA", "a_full_reject: assert property"),
    "ANC-SVA-A-WRITE-HOLD": ("ART-SVA", "a_write_hold: assert property"),
    "ANC-SVA-A-MEM-HOLD": ("ART-SVA", "a_mem_hold: assert property"),
}
LEAVES = {
    "A": (["ANC-RTL-WR-ACCEPT"], "ANC-SVA-A-FULL-REJECT",
          "a_full_reject: assert property (@(posedge clk) rst_n && full && wr_en |-> !wr_accept);"),
    "B": (["ANC-RTL-WR-GUARD", "ANC-RTL-WR-PTR"], "ANC-SVA-A-WRITE-HOLD",
          "a_write_hold: assert property (@(posedge clk) rst_n && !wr_accept |=> $stable(wr_ptr));"),
    "C": (["ANC-RTL-WR-GUARD", "ANC-RTL-WR-MEM"], "ANC-SVA-A-MEM-HOLD",
          "a_mem_hold: assert property (@(posedge clk) rst_n && !wr_accept |=> $stable(mem[i]));"),
}
STATEMENTS = {
    "A": RANGES["ANC-SPEC-003-A"][1],
    "B": RANGES["ANC-SPEC-003-B"][1],
    "C": RANGES["ANC-SPEC-003-C"][1],
}


def digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


def audit(project=PROJECT):
    errors, observed, leaves, sources = [], {}, {}, {}

    def record(kind, ident):
        try:
            obj = json.loads((project / ".sael" / kind / (ident + ".json")).read_text(encoding="utf-8"))
            if obj["id"] != ident:
                raise ValueError("record id differs")
            return obj
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errors.append(f"{ident}: {exc}")
            return {}

    for ident, (path, kind) in SOURCES.items():
        artifact = record("artifacts", ident)
        try:
            # Universal newline decoding matches the fixture's LF content hashes.
            content = (project / path).read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            errors.append(f"{ident}: {exc}")
            continue
        sources[ident] = content
        actual = digest(content)
        if (artifact.get("path"), artifact.get("artifactKind"), artifact.get("contentHash")) != (path, kind, actual):
            errors.append(f"{ident}: artifact path, kind or content hash mismatch")
    for ident, (artifact, expected) in RANGES.items():
        anchor = record("anchors", ident)
        try:
            span = anchor["snapshot"]["span"]
            lines = sources[artifact].splitlines()
            first, last = span["startLine"] - 1, span["endLine"] - 1
            start, end = span["startColumn"] - 1, span["endColumn"] - 1
            if not (0 <= first <= last < len(lines) and 0 <= start < len(lines[first])
                    and 0 < end <= len(lines[last]) and (first != last or start < end)):
                raise ValueError("invalid span")
            actual = (lines[first][start:end] if first == last else
                      "\n".join([lines[first][start:], *lines[first+1:last], lines[last][:end]]))
            observed[ident] = dict(artifact=artifact, span=span, textHash=digest(actual))
            if (anchor["artifact"] != artifact or anchor["locator"]["type"] != "range"
                    or anchor["locator"]["textHash"] != digest(expected)
                    or anchor["snapshot"]["contentHash"] != digest(sources[artifact])
                    or actual != expected):
                errors.append(f"{ident}: range, text or snapshot mismatch")
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(f"{ident}: {exc}")

    for leaf, (rtl, sva, property_text) in LEAVES.items():
        req_id = f"REQ-FIFO-003-{leaf}"
        req = record("requirements", req_id)
        trace_id = f"TR-RTL-003-{leaf}"
        trace = record("traces", trace_id)
        if (req.get("parent") != "REQ-FIFO-003" or req.get("verificationScope") != "leaf"
                or req.get("sourceAnchors") != [f"ANC-SPEC-003-{leaf}"]
                or req.get("statement") != STATEMENTS[leaf]):
            errors.append(f"{req_id}: parent or source linkage mismatch")
        expected_anchors = [dict(anchorId=a, role="implementation", order=i) for i, a in enumerate(rtl)]
        if (trace.get("from") != {"id": req_id} or trace.get("to") != {"id": "ART-RTL"}
                or trace.get("relation") != "implemented_by" or trace.get("anchors") != expected_anchors):
            errors.append(f"{trace_id}: implementation linkage mismatch")
        if len(rtl) == 2 and all(a in observed for a in rtl):
            guard_line = observed[rtl[0]]["span"]["startLine"]
            update_line = observed[rtl[1]]["span"]["startLine"]
            if update_line != guard_line + (2 if leaf == "B" else 1):
                errors.append(f"{trace_id}: update is not adjacent to write guard")
            if leaf == "B":
                mem = observed.get("ANC-RTL-WR-MEM", {}).get("span", {})
                if mem.get("startLine") != guard_line + 1:
                    errors.append(f"{trace_id}: pointer update is outside expected write block")
        # Anchor covers only the label. Check the associated property body too.
        span = observed.get(sva, {}).get("span")
        if span:
            lines = sources["ART-SVA"].splitlines()
            index = span["startLine"] - 1
            fragment = " ".join(line.strip() for line in lines[index:index+2])
            if fragment != property_text:
                errors.append(f"{sva}: property body mismatch")
            if leaf == "C" and (index == 0 or lines[index-1].strip() !=
                                "for (genvar i = 0; i < DEPTH; i++) begin : g_mem_hold"):
                errors.append(f"{sva}: memory assertion is outside expected generate loop")
        else:
            errors.append(f"{sva}: property unavailable")
        leaves[req_id] = dict(implementationTrace=trace_id, svaCandidate=sva,
                              svaLinkStatus="candidate_only")
    return dict(scope="lexical_trace_audit", status="failed" if errors else "matched",
                sources={k: digest(v) for k, v in sources.items()}, ranges=observed,
                leaves=leaves, errors=errors, functionalProof=False, humanReview="unverified")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    result = audit()
    output = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.report:
        args.report.write_text(output, encoding="utf-8")
    else:
        print(output, end="")
    return int(bool(result["errors"]))


if __name__ == "__main__":
    raise SystemExit(main())
