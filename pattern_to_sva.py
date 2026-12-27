"""EXT-133 candidate (docs/verification-code-generation-contract.md §5, §9, §12): bounded pattern -> SVA draft.

Only a known-binary, single-sample antecedent with one-bit result terms is converted. Everything else is
reported as needs_input/unsupported and nothing is invented. Output is a draft: never approved, never run.
"""
import re

IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
RESERVED = {"assert", "assume", "cover", "property", "module", "begin", "end", "disable", "iff", "posedge",
            "negedge", "logic", "wire", "reg", "input", "output", "if", "else", "bind", "restrict"}
OFFSET_OP = {0: "|->", 1: "|=>"}
POST_MARK = "post["


def _ident(value):
    return isinstance(value, str) and IDENT.fullmatch(value) is not None and value not in RESERVED


def _terms(items, observables=None):
    if not isinstance(items, list) or not items:
        return None, "terms missing"
    parts = []
    for t in items:
        if not isinstance(t, dict) or not _ident(t.get("signal")) or t.get("value") not in (0, 1) \
                or isinstance(t.get("value"), bool):
            return None, "term must be {signal: identifier, value: 0|1}"
        if observables is not None and t["signal"] not in observables:
            return None, "signal not among checkpoint observables: " + t["signal"]
        parts.append(t["signal"] if t["value"] else "!" + t["signal"])
    return " && ".join(parts), None


def _label(cp_id):
    name = "a_" + re.sub(r"[^A-Za-z0-9_]", "_", str(cp_id))
    return name if _ident(name) else None


def convert(pattern, bindings):
    """bindings: {checkpointId: {clock, resetSignal?, antecedent:[term], result:[term], offset:0|1,
    inputsStable: true, sourceAnchorRefs?}}. Returns a GenerationResult-like dict."""
    artifacts, unsupported, needs_input, unconverted, seen = [], [], [], [], set()
    stim_ids = {s.get("id") for s in pattern.get("stimulus", [])}
    checkpoints = pattern.get("expected", [])
    for cp in checkpoints:
        cid = cp.get("id")

        def reject(bucket, reason):
            bucket.append(dict(checkpointRef=cid, reason=reason))

        b = (bindings or {}).get(cid)
        if b is None:
            reject(needs_input, "no binding supplied; natural-language expectation is not converted")
            continue
        if POST_MARK in str(cp.get("timing", "")):
            reject(unsupported, "post/next-sample observation needs an approved observation adapter")
            continue
        if cp.get("stimulusRef") not in stim_ids:
            reject(unsupported, "stimulusRef does not resolve in the pattern")
            continue
        if not _ident(b.get("clock")) or b.get("offset") not in OFFSET_OP or isinstance(b.get("offset"), bool):
            reject(needs_input, "clock identifier and offset (0|1) are required")
            continue
        if b.get("inputsStable") is not True:
            reject(needs_input, "input stability is not approved")
            continue
        reset = b.get("resetSignal")
        if reset is None:
            reject(needs_input, "reset binding is required")
            continue
        if not _ident(reset):
            reject(unsupported, "invalid reset signal identifier")
            continue
        ante, err = _terms(b.get("antecedent"))
        if err:
            reject(unsupported, "antecedent: " + err)
            continue
        res, err = _terms(b.get("result"), set(cp.get("observables", [])))
        if err:
            reject(unsupported, "result: " + err)
            continue
        label = _label(cid)
        if label is None or label in seen:
            reject(unsupported, "generated identifier invalid or colliding")
            continue
        pre = b.get("preconditionRefs", [])
        known_pre = {p.get("id") for p in pattern.get("preconditions", [])}
        if not isinstance(pre, list) or any(p not in known_pre for p in pre):
            reject(unsupported, "preconditionRefs do not resolve in the pattern")
            continue
        required_pre = set(cp.get('preconditionRefs', known_pre))
        if not required_pre <= set(pre):
            reject(needs_input, "precondition binding is incomplete")
            continue
        seen.add(label)
        covered = {t["signal"] for t in b["result"]}
        for o in cp.get("observables", []):
            if o not in covered:
                unconverted.append(dict(checkpointRef=cid, field="observables", text=o))
        ante = f"{reset} && {ante}"
        text = f"{label}: assert property (@(posedge {b['clock']}) ({ante}) {OFFSET_OP[b['offset']]} {res});"
        artifacts.append(dict(
            id=label, role="assertion", text=text, status="draft",
            sourceMap=dict(patternRef=pattern.get("id"), checkpointRef=cid, stimulusRef=cp["stimulusRef"],
                           preconditionRefs=[p.get("id") for p in pattern.get("preconditions", [])],
                           checkpointPreconditionRefs=list(pre),
                           preconditionsMappedPerCheckpoint="preconditionRefs" in b,
                           observationRefs=list(cp.get("observables", [])),
                           obligationRefs=list(cp.get("obligationRefs", [])),
                           sourceAnchorRefs=list(b.get("sourceAnchorRefs", [])))))
    partial_cps = {u["checkpointRef"] for u in unconverted}
    mapped = {a["sourceMap"]["checkpointRef"] for a in artifacts} - partial_cps
    unmapped = [c.get("id") for c in checkpoints if c.get("id") not in mapped]
    if not artifacts:
        status = "unsupported" if unsupported and not needs_input else "needs_input"
    else:
        status = "partial" if unmapped else "draft"
    return dict(planRef=pattern.get("id"), status=status, artifacts=artifacts, unmappedCheckpointRefs=unmapped,
                unsupported=unsupported, needsInput=needs_input, unconvertedSyntax=unconverted,
                autoApproved=False, autoExecuted=False, compileRefs=[], controlRunRefs=[], reviewRef=None,
                limitations=["known-binary scope only", "no compile/simulation performed",
                             "same-template re-extraction is not independent semantic validation"])
