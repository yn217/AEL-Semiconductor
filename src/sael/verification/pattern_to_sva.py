"""EXT-133 candidate (docs/verification-code-generation-contract.md §5, §9, §12): bounded pattern -> SVA draft.

Only a known-binary, single-sample antecedent with one-bit result terms is converted. Everything else is
reported as needs_input/unsupported and nothing is invented. Output is a draft: never approved, never run.
"""
import re

IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
RESERVED = {"assert", "assume", "cover", "property", "module", "begin", "end", "disable", "iff", "posedge",
            "negedge", "logic", "wire", "reg", "input", "output", "if", "else", "bind", "restrict"}
RESERVED.update("""always always_comb always_ff always_latch and assign automatic bit byte case casex casez class
checker clocking const default endcase endclass endclocking endfunction endgenerate endinterface endmodule
endpackage endproperty endsequence endtask enum event expect for force foreach forever fork function generate
genvar import inout int integer interface join localparam logic longint modport package parameter program real
ref repeat return shortint signed static string struct task time typedef union unsigned virtual void wait while
with""".split())
OFFSET_OP = {0: "|->", 1: "|=>"}
POST_MARK = "post["


def _ident(value):
    return isinstance(value, str) and IDENT.fullmatch(value) is not None and value not in RESERVED


def _terms(items, observables=None):
    if not isinstance(items, list) or not items:
        return None, "terms missing"
    parts, signals = [], set()
    for t in items:
        if not isinstance(t, dict) or not _ident(t.get("signal")) or type(t.get("value")) is not int \
                or t["value"] not in (0, 1):
            return None, "term must be {signal: identifier, value: 0|1}"
        if t["signal"] in signals:
            return None, "duplicate signal term: " + t["signal"]
        signals.add(t["signal"])
        if observables is not None and t["signal"] not in observables:
            return None, "signal not among checkpoint observables: " + t["signal"]
        parts.append(t["signal"] if t["value"] else "!" + t["signal"])
    return " && ".join(parts), None


def reference_list(value):
    return isinstance(value, list) and all(isinstance(v, str) and v.strip() for v in value) and len(set(value)) == len(value)


def _label(cp_id):
    name = "a_" + re.sub(r"[^A-Za-z0-9_]", "_", str(cp_id))
    return name if _ident(name) else None


def precondition_text_entries(pattern):
    return [dict(preconditionRef=p.get("id"), field="text", text=p.get("text")) for p in pattern.get("preconditions", [])]


def convert(pattern, bindings):
    """bindings: {checkpointId: {clock, resetSignal?, antecedent:[term], result:[term], offset:0|1,
    inputsStable: true, sourceAnchorRefs?}}. Returns a GenerationResult-like dict."""
    bindings = bindings if isinstance(bindings, dict) else {}
    artifacts, unsupported, needs_input, unconverted, seen = [], [], [], [], set()
    stim_ids = {s.get("id") for s in pattern.get("stimulus", [])}
    checkpoints = pattern.get("expected", [])
    pre_ids = [p.get("id") for p in pattern.get("preconditions", [])]
    for cp in checkpoints:
        cid = cp.get("id")

        def reject(bucket, reason):
            bucket.append(dict(checkpointRef=cid, stimulusRef=cp.get("stimulusRef"),
                               observationRefs=list(cp.get("observables", [])), preconditionRefs=pre_ids,
                               reason=reason))

        b = bindings.get(cid)
        if b is None:
            reject(needs_input, "no binding supplied; natural-language expectation is not converted")
            continue
        if not isinstance(b, dict):
            reject(unsupported, "binding must be an object")
            continue
        if POST_MARK in str(cp.get("timing", "")):
            reject(unsupported, "post/next-sample observation needs an approved observation adapter")
            continue
        if cp.get("stimulusRef") not in stim_ids:
            reject(unsupported, "stimulusRef does not resolve in the pattern")
            continue
        if not _ident(b.get("clock")) or type(b.get("offset")) is not int or b["offset"] not in OFFSET_OP:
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
        timing = b.get("timingBasis")
        if (not isinstance(timing, dict) or timing.get("checkpointTiming") != cp.get("timing") or
                not reference_list(b.get("sourceAnchorRefs")) or not timing.get("sourceRef") or
                timing["sourceRef"] not in b["sourceAnchorRefs"] or
                timing.get("clockEdge") not in ("posedge", "negedge") or
                type(timing.get("resetActive")) is not int or timing["resetActive"] not in (0, 1) or
                timing.get("observationPhase") != "sample" or type(timing.get("offset")) is not int or
                timing["offset"] != b["offset"]):
            reject(needs_input, "explicit source-bound clock, reset and sample timing basis required")
            continue
        match = re.fullmatch(r"sample\[n(?:\+([0-9]+))?\](?: \(each applicable edge\))?", str(cp.get("timing", "")))
        if not match or int(match.group(1) or 0) != b["offset"]:
            reject(unsupported, "sample timing offset does not match checkpoint")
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
        if not reference_list(pre) or any(p not in known_pre for p in pre):
            reject(unsupported, "preconditionRefs do not resolve in the pattern")
            continue
        if not reference_list(b.get("sourceAnchorRefs", [])):
            reject(unsupported, "sourceAnchorRefs must be a list of distinct references")
            continue
        if "preconditionRefs" in cp and not reference_list(cp["preconditionRefs"]):
            reject(unsupported, "checkpoint preconditionRefs must be a list of distinct references")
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
        reset_inactive = reset if timing["resetActive"] == 0 else "!" + reset
        ante = f"{reset_inactive} && {ante}"
        text = f"{label}: assert property (@({timing['clockEdge']} {b['clock']}) ({ante}) {OFFSET_OP[b['offset']]} {res});"
        artifacts.append(dict(
            id=label, role="assertion", text=text, status="draft",
            sourceMap=dict(patternRef=pattern.get("id"), checkpointRef=cid, stimulusRef=cp["stimulusRef"],
                           preconditionRefs=[p.get("id") for p in pattern.get("preconditions", [])],
                           checkpointPreconditionRefs=list(pre),
                           preconditionsMappedPerCheckpoint="preconditionRefs" in b,
                           observationRefs=list(cp.get("observables", [])),
                           obligationRefs=list(cp.get("obligationRefs", [])),
                           sourceAnchorRefs=list(b.get("sourceAnchorRefs", [])), timingBasis=dict(timing))))
    drafted = {a["sourceMap"]["checkpointRef"] for a in artifacts}
    for cp in checkpoints:
        if cp.get("id") not in drafted:
            unconverted.append(dict(checkpointRef=cp.get("id"), field="expected", text=cp.get("expected")))
            unconverted += [dict(checkpointRef=cp.get("id"), field="observables", text=o)
                            for o in cp.get("observables", [])]
    unconverted += precondition_text_entries(pattern)
    stimuli = pattern.get("stimulus", [])
    for st in stimuli:
        unconverted += [dict(stimulusRef=st.get("id"), field=k, text=v) for k, v in st.items() if k != "id"]
    ledger = [dict(stimulusRef=st.get("id"),
                   checkpointRefs=[c.get("id") for c in checkpoints if c.get("stimulusRef") == st.get("id")])
              for st in stimuli]
    partial_cps = {u["checkpointRef"] for u in unconverted if u.get("field") == "observables"}
    mapped = drafted - partial_cps
    unmapped = [c.get("id") for c in checkpoints if c.get("id") not in mapped]
    if not artifacts:
        status = "unsupported" if unsupported and not needs_input else "needs_input"
    else:
        status = "partial" if unmapped else "draft"
    return dict(planRef=pattern.get("id"), status=status, artifacts=artifacts, unmappedCheckpointRefs=unmapped,
                unsupported=unsupported, needsInput=needs_input, unconvertedSyntax=unconverted,
                stimulusLedger=ledger, autoApproved=False, autoExecuted=False, compileRefs=[], controlRunRefs=[],
                reviewRef=None,
                limitations=["known-binary scope only", "no compile/simulation performed",
                             "same-template re-extraction is not independent semantic validation"])
