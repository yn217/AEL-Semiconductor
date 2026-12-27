"""EXT-133 candidate (docs/verification-code-generation-contract.md §4, §8, §9): bounded pattern -> UVM candidates.

Sequence/driver/monitor candidates only from explicitly typed bindings. Natural-language stimulus/expectation is
never converted; it is listed in needsInput/unsupported/unconvertedSyntax. Output is a draft: never approved, never
run, never compiled. The driver is always a non-executable stub (driver protocol is not resolved by this module).
"""
import re

from pattern_to_sva import POST_MARK, _ident, precondition_text_entries, reference_list

MAX_REPEAT = 1024


def _name(prefix, raw):
    name = prefix + re.sub(r"[^A-Za-z0-9_]", "_", str(raw))
    return name if _ident(name) else None


def _assignments(items):
    if not isinstance(items, list) or not items:
        return None
    out, signals = [], set()
    for a in items:
        if not isinstance(a, dict) or not _ident(a.get("signal")) or type(a.get("value")) is not int \
                or a.get("value") not in (0, 1):
            return None
        if a["signal"] in signals:
            return None
        signals.add(a["signal"])
        out.append((a["signal"], a["value"]))
    return out


def convert(pattern, bindings):
    """bindings: {itemType, vifType, stimulus:{stimId:{assignments:[{signal,value}]}},
    checkpoints:{cpId:{preconditionRefs?, sourceAnchorRefs?}}}. Returns a GenerationResult-like dict."""
    bindings = bindings if isinstance(bindings, dict) else {}
    artifacts, unsupported, needs_input, unconverted, seen = [], [], [], [], set()
    pre_ids = [p.get("id") for p in pattern.get("preconditions", [])]
    stimuli = pattern.get("stimulus", [])
    stim_ids = {s.get("id") for s in stimuli}
    item_type, vif_type = bindings.get("itemType"), bindings.get("vifType")
    cp_bind = bindings.get("checkpoints") if isinstance(bindings.get("checkpoints"), dict) else {}
    stim_bind = bindings.get("stimulus") if isinstance(bindings.get("stimulus"), dict) else {}

    def cp_refs(cp):
        b = cp_bind.get(cp.get("id")) or {}
        if not isinstance(b, dict):
            return [], [], False
        pre, anchors = b.get("preconditionRefs", []), b.get("sourceAnchorRefs", [])
        valid = reference_list(pre) and reference_list(anchors)
        return (pre if valid else []), (anchors if valid else []), valid

    def add(art_id, role, text, status, **sm):
        if art_id is None or art_id in seen:
            return False
        seen.add(art_id)
        artifacts.append(dict(id=art_id, role=role, text=text, status=status,
                              sourceMap=dict(patternRef=pattern.get("id"), **sm)))
        return True

    action_text_sids = set()
    for st in stimuli:
        sid = st.get("id")
        if not _ident(item_type):
            needs_input.append(dict(stimulusRef=sid, reason="sequence_item type binding missing"))
            unconverted.append(dict(stimulusRef=sid, text=st.get("action")))
            action_text_sids.add(sid)
            continue
        stimulus_binding = stim_bind.get(sid) or {}
        asg = _assignments(stimulus_binding.get("assignments") if isinstance(stimulus_binding, dict) else None)
        rep = st.get("repeat")
        if asg is None:
            needs_input.append(dict(stimulusRef=sid, reason="typed assignments missing; action text is not converted"))
            unconverted.append(dict(stimulusRef=sid, text=st.get("action")))
            action_text_sids.add(sid)
            continue
        if not isinstance(rep, int) or isinstance(rep, bool) or not 1 <= rep <= MAX_REPEAT:
            unsupported.append(dict(stimulusRef=sid, reason="repeat must be an integer in 1.." + str(MAX_REPEAT)))
            continue
        body = "".join(f"    req.{s} = {v};\n" for s, v in asg)
        text = (f"class {_name('seq_', sid)} extends uvm_sequence #({item_type});\n  task body();\n"
                f"    repeat ({rep}) begin\n    {item_type} req = {item_type}::type_id::create(\"req\");\n"
                f"    start_item(req);\n{body}    finish_item(req);\n    end\n  endtask\nendclass")
        refs = [c.get("id") for c in pattern.get("expected", []) if c.get("stimulusRef") == sid]
        ob = [o for c in pattern.get("expected", []) if c.get("stimulusRef") == sid for o in c.get("obligationRefs", [])]
        if not add(_name("seq_", sid), "sequence", text, "draft", stimulusRef=sid, checkpointRefs=refs,
                   preconditionRefs=[p.get("id") for p in pattern.get("preconditions", [])], obligationRefs=ob,
                   sourceAnchorRefs=[]):
            unsupported.append(dict(stimulusRef=sid, reason="generated identifier invalid or colliding"))
    for st in stimuli:
        sid = st.get("id")
        for key in st:
            if key in ("id", "repeat") or (key == "action" and sid in action_text_sids):
                continue
            unconverted.append(dict(stimulusRef=sid, field=key, text=st[key]))
    if stimuli:
        drv_id = "drv_" + re.sub(r"[^A-Za-z0-9_]", "_", str(pattern.get("id")))
        add(drv_id, "driver_adapter",
            "// STUB: driver protocol/clocking/handshake unresolved; not executable", "stub",
            stimulusRefs=[s.get("id") for s in stimuli], checkpointRefs=[], obligationRefs=[], sourceAnchorRefs=[],
            preconditionRefs=[p.get("id") for p in pattern.get("preconditions", [])])

    for cp in pattern.get("expected", []):
        cid = cp.get("id")
        pre, anchors, refs_valid = cp_refs(cp)
        obs = list(cp.get("observables", []))

        def reject(bucket, reason):
            bucket.append(dict(checkpointRef=cid, stimulusRef=cp.get("stimulusRef"), observationRefs=obs,
                               preconditionRefs=pre_ids, checkpointPreconditionRefs=pre, reason=reason))
        if cid not in cp_bind:
            reject(needs_input, "no binding supplied; natural-language expectation is not converted")
            continue
        if not refs_valid:
            reject(unsupported, "preconditionRefs/sourceAnchorRefs must be lists of distinct references")
            continue
        if POST_MARK in str(cp.get("timing", "")):
            reject(unsupported, "post/next-sample observation needs an approved observation adapter")
            continue
        if cp.get("stimulusRef") not in stim_ids:
            reject(unsupported, "stimulusRef does not resolve in the pattern")
            continue
        if not _ident(vif_type):
            reject(needs_input, "virtual interface type binding missing")
            continue
        bad_pre = [p for p in pre if p not in pre_ids]
        if bad_pre:
            reject(unsupported, "preconditionRefs do not resolve: " + ",".join(map(str, bad_pre)))
            continue
        if "preconditionRefs" in cp and not reference_list(cp["preconditionRefs"]):
            reject(unsupported, "checkpoint preconditionRefs must be a list of distinct references")
            continue
        if not set(cp.get('preconditionRefs', pre_ids)) <= set(pre):
            reject(needs_input, "precondition binding is incomplete")
            continue
        if not obs or not all(_ident(o) for o in obs):
            reject(unsupported, "observables missing or not identifiers")
            continue
        sample = "".join(f"    // observe {o}\n" for o in obs)
        mon = _name("mon_", cid)
        text = (f"class {mon} extends uvm_monitor;\n  virtual {vif_type} vif;\n  task run_phase(uvm_phase phase);\n"
                f"    // sample at each applicable edge; check is not implemented here\n{sample}  endtask\nendclass")
        if not add(mon, "monitor_adapter", text, "draft", checkpointRef=cid, stimulusRef=cp["stimulusRef"],
                   checkpointPreconditionRefs=pre, observationRefs=obs,
                   obligationRefs=list(cp.get("obligationRefs", [])), sourceAnchorRefs=anchors):
            reject(unsupported, "generated identifier invalid or colliding")

    drafted = {a["sourceMap"]["checkpointRef"] for a in artifacts if a["role"] == "monitor_adapter"}
    for cp in pattern.get("expected", []):
        cid = cp.get("id")
        unconverted.append(dict(checkpointRef=cid, field="expected", text=cp.get("expected")))
        if cid in drafted:
            unconverted.append(dict(checkpointRef=cid, field="timing", text=cp.get("timing")))
        else:
            unconverted += [dict(checkpointRef=cid, field="observables", text=o) for o in cp.get("observables", [])]
    unconverted += precondition_text_entries(pattern)
    mapped = drafted - {u["checkpointRef"] for u in unconverted if u.get("field") in ("expected", "observables")}
    unmapped = [c.get("id") for c in pattern.get("expected", []) if c.get("id") not in mapped]
    drafts = [a for a in artifacts if a["status"] == "draft"]
    if not drafts:
        status = "unsupported" if unsupported and not needs_input else "needs_input"
    else:
        status = "partial" if unmapped or needs_input or unsupported else "draft"
    return dict(planRef=pattern.get("id"), status=status, artifacts=artifacts, unmappedCheckpointRefs=unmapped,
                unsupported=unsupported, needsInput=needs_input, unconvertedSyntax=unconverted,
                autoApproved=False, autoExecuted=False, compileRefs=[], controlRunRefs=[], reviewRef=None,
                limitations=["candidate text only; no UVM compile/simulation performed",
                             "driver is a non-executable stub",
                             "no scoreboard/coverage generated; monitor does not evaluate expectations",
                             "existing UVM environment/factory/sequencer not resolved"])
