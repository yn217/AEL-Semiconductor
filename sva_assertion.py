"""Timing and evidence contract for SVA rows produced by sva_adapter (docs/59 9.2).

Pure interpretation of already-extracted syntax spans. Anything not stated by the
spec or not derivable from the syntax is returned as "unknown".
"""
import re

SEQUENCE_KINDS = {"DelayedSequenceExpr", "DelayedSequenceElement", "SequenceRepetition",
                  "ConsecutiveRepetition", "NonconsecutiveRepetition", "GotoRepetition",
                  "FirstMatchSequenceExpr", "ThroughoutSequenceExpr", "WithinSequenceExpr",
                  "IntersectSequenceExpr"}
OFFSETS = {"|->": 0, "|=>": 1}
TEMPORAL_LIMIT = 16
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_$]*")
UNKNOWN = "unknown"


def _inside(inner, outer):
    a = (inner["startLine"], inner["startColumn"])
    b = (inner["endLine"], inner["endColumn"])
    return (outer["startLine"], outer["startColumn"]) <= a and b <= (outer["endLine"], outer["endColumn"])


def _spans(row):
    c = row.get("components", {})
    sampled = [dict(text=t["text"], span=t["span"]) for t in c.get("temporal", [])
               if t["kind"] == "InvocationExpression"]
    return dict(clocking=c.get("clock"), disableIff=c.get("disable"), antecedent=c.get("antecedent"),
                consequent=c.get("consequent"), sampledValueFunctions=sampled)


def _unknown(row, reason):
    return dict(status=UNKNOWN, reason=reason, kind=row.get("kind"), name=row.get("name", ""),
                spans=_spans(row), relation=None)


def interpret(row):
    """Return the time/evidence contract for one adapter row."""
    kind = row.get("kind")
    if kind == "bind":
        c = row.get("components", {})
        return dict(status="structural", kind=kind, name=row.get("name", ""), relation=None,
                    spans=dict(bindTarget=c.get("target"), bindInstantiation=c.get("instantiation")),
                    note="bind is a placement, not a timing relation; per-target instances are not merged")
    if kind not in ("assert", "assume", "cover", "restrict", "property"):
        return _unknown(row, "unsupported construct")
    c = row.get("components", {})
    if not c.get("clock"):
        return _unknown(row, "no explicit clocking event; inferred clock is not assumed")
    op = c.get("implication")
    result = dict(status="determined", kind=kind, name=row.get("name", ""), spans=_spans(row),
                  sampling=dict(region="preponed_sampled_values",
                                postNbaExpectationCheckedBySameEdgeSample=False),
                  disable=None)
    if c.get("disable"):
        result["disable"] = dict(mechanism="disable_iff", equivalentToSynchronousReset=False)
    if op is None:
        result["relation"] = None
        result["note"] = "no implication; per-edge evaluation relative to the clocking event"
        return result
    if op not in OFFSETS:
        return _unknown(row, "unsupported implication operator " + op)
    temporal = c.get("temporal", [])
    if len(temporal) >= TEMPORAL_LIMIT:
        return _unknown(row, "temporal span list is truncated; antecedent shape not decidable")
    ante = c.get("antecedent")
    if not ante or not c.get("consequent"):
        return _unknown(row, "antecedent or consequent span missing")
    in_ante = [t for t in temporal if t["kind"] in SEQUENCE_KINDS and _inside(t["span"], ante["span"])]
    if in_ante:
        shape, anchor = "sequence", "antecedent_sequence_end"
    elif ante.get("truncated"):
        return _unknown(row, "antecedent text truncated; shape not decidable")
    else:
        shape, anchor = "single_cycle_syntax", "antecedent_sample_edge"
        if IDENT.fullmatch(ante["text"].strip()):
            result["note"] = "bare identifier: a named sequence reference is not resolved"
    result["relation"] = dict(operator=op, antecedentShape=shape, base=anchor,
                              consequentEdgeOffset=OFFSETS[op],
                              consequentEdge="same_edge_as_base" if OFFSETS[op] == 0 else "next_edge_after_base")
    return result
