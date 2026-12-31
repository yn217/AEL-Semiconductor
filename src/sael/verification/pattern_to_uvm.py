"""EXT-133 candidate (docs/verification-code-generation-contract.md §4, §8, §9): bounded pattern -> UVM candidates.

Sequence/driver/monitor candidates only from explicitly typed bindings. Natural-language stimulus/expectation is
never converted; it is listed in needsInput/unsupported/unconvertedSyntax. Output is a draft: never approved, never
run, never compiled. The driver is always a non-executable stub (driver protocol is not resolved by this module).
"""
import re

from pattern_to_sva import POST_MARK, _ident, _terms, precondition_text_entries, reference_list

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


def _checker_text(name, vif_type, binding, observables):
    """Generate only a source-bound, clocking-block sampled binary checker."""
    if not isinstance(binding, dict):
        return None, "checker binding must be an object"
    if (not _ident(binding.get("clockingBlock")) or not _ident(binding.get("resetSignal"))
            or type(binding.get("resetActive")) is not int or binding["resetActive"] not in (0, 1)
            or type(binding.get("offset")) is not int or binding["offset"] not in (0, 1)
            or binding.get("inputsStable") is not True
            or binding.get("unknownPolicy") not in ("ERROR", "REPORT")):
        return None, "clocking block, reset polarity, offset, stability and unknown policy required"
    for field, allowed in (("antecedent", None), ("result", set(observables))):
        _, error = _terms(binding.get(field), allowed)
        if error:
            return None, field + ": " + error
    cb = binding["clockingBlock"]
    signal = lambda s: "vif." + cb + "." + s
    ante = binding["antecedent"]
    result = binding["result"]
    unknown = " || ".join("$isunknown(" + signal(t["signal"]) + ")" for t in result)
    mismatch = " || ".join("(" + signal(t["signal"]) + " !== 1'b" + str(t["value"]) + ")" for t in result)
    condition = " && ".join("(" + signal(t["signal"]) + " === 1'b" + str(t["value"]) + ")" for t in ante)
    report = "`uvm_error" if binding["unknownPolicy"] == "ERROR" else "`uvm_warning"
    check = (f"    if ({unknown})\n      {report}(\"{name}\", \"Unknown sampled result\")\n"
             f"    else if ({mismatch})\n      `uvm_error(\"{name}\", \"Sampled result mismatch\")\n")
    pending = binding["offset"] == 1
    text = (f"class {name} extends uvm_component;\n  `uvm_component_utils({name})\n"
            f"  virtual {vif_type} vif;\n"
            f"  function new(string name, uvm_component parent);\n    super.new(name, parent);\n  endfunction\n"
            + f'  function void build_phase(uvm_phase phase);\n    super.build_phase(phase);\n'
            + f'    if (!uvm_config_db#(virtual {vif_type})::get(this, "", "vif", vif))\n'
            + f'      `uvm_fatal("{name}", "Virtual interface not configured")\n  endfunction\n'
            + ("  bit pending;\n" if pending else "")
            + f"  function void check_sample();\n{check}  endfunction\n"
            + f"  task run_phase(uvm_phase phase);\n    forever begin\n      @(vif.{cb});\n"
            + f"      if ({signal(binding['resetSignal'])} !== 1'b{1 - binding['resetActive']}) begin\n"
            + ("        pending = 0;\n" if pending else "")
            + "      end else begin\n"
            + ("        if (pending) check_sample();\n        pending = 0;\n" if pending else "")
            + f"        if ($isunknown({{{', '.join(signal(t['signal']) for t in ante)}}}))\n"
            + f"          {report}(\"{name}\", \"Unknown sampled antecedent\")\n"
            + f"        else if ({condition}) " + ("pending = 1;" if pending else "check_sample();") + "\n"
            + "      end\n    end\n  endtask\n"
            + ("  function void final_phase(uvm_phase phase);\n    if (pending)\n"
               f"      `uvm_warning(\"{name}\", \"Pending observation at end of run\")\n  endfunction\n" if pending else "")
            + "endclass")
    return text, None


def _driver_text(name, item_type, vif_type, binding, stimulus, stimulus_bindings):
    """Generate a single-outstanding ready/valid driver only for explicit bindings."""
    if not isinstance(binding, dict) or not _ident(item_type) or not _ident(vif_type):
        return None, "item and virtual interface types are required"
    if (not all(_ident(binding.get(k)) for k in ("clockingBlock", "resetSignal", "validSignal", "readySignal"))
            or type(binding.get("resetActive")) is not int or binding["resetActive"] not in (0, 1)
            or type(binding.get("timeoutCycles")) is not int or not 1 <= binding["timeoutCycles"] <= 1000000):
        return None, "clocking block, reset polarity, ready/valid and timeout are required"
    fields = binding.get("fields")
    controls = {binding[k] for k in ("resetSignal", "validSignal", "readySignal")}
    if (len(controls) != 3 or not isinstance(fields, list) or not fields
            or not all(_ident(f) for f in fields) or len(set(fields)) != len(fields) or controls.intersection(fields)):
        return None, "distinct payload fields and control signals are required"
    for step in stimulus:
        entry = stimulus_bindings.get(step.get("id"))
        assignments = _assignments(entry.get("assignments") if isinstance(entry, dict) else None)
        if assignments is None or {s for s, _ in assignments} != set(fields):
            return None, "each stimulus must bind every driver field"
    cb = binding["clockingBlock"]
    reset = f"vif.{cb}.{binding['resetSignal']}"
    valid = f"vif.{cb}.{binding['validSignal']}"
    ready = f"vif.{cb}.{binding['readySignal']}"
    inactive = 1 - binding["resetActive"]
    drives = "".join(f"          vif.{cb}.{field} <= req.{field};\n" for field in fields)
    text = (f"class {name} extends uvm_driver #({item_type});\n"
            f"  `uvm_component_utils({name})\n  virtual {vif_type} vif;\n"
            f"  function new(string name, uvm_component parent);\n    super.new(name, parent);\n  endfunction\n"
            f'  function void build_phase(uvm_phase phase);\n    super.build_phase(phase);\n'
            f'    if (!uvm_config_db#(virtual {vif_type})::get(this, "", "vif", vif))\n'
            f'      `uvm_fatal("{name}", "Virtual interface not configured")\n  endfunction\n'
            f"  task run_phase(uvm_phase phase);\n    bit sent;\n    int cycles;\n"
            f"    @(vif.{cb});\n    {valid} <= 1'b0;\n    forever begin\n"
            f"      seq_item_port.get_next_item(req);\n      sent = 0;\n      cycles = 0;\n"
            f"      do begin\n        @(vif.{cb});\n        cycles++;\n"
            f"      end while ({reset} !== 1'b{inactive} && cycles < {binding['timeoutCycles']});\n"
            f"      if ({reset} === 1'b{inactive}) begin\n{drives}          {valid} <= 1'b1;\n"
            f"        cycles = 0;\n        do begin\n          @(vif.{cb});\n          cycles++;\n"
            f"          if ({reset} === 1'b{inactive} && {ready} === 1'b1) sent = 1;\n"
            f"        end while (!sent && {reset} === 1'b{inactive} && cycles < {binding['timeoutCycles']});\n"
            f"        {valid} <= 1'b0;\n      end\n"
            f'      if (!sent) `uvm_error("{name}", "Transaction aborted or handshake timed out")\n'
            f"      seq_item_port.item_done();\n    end\n  endtask\nendclass")
    return text, None


def convert(pattern, bindings):
    """bindings: {itemType, vifType, stimulus:{stimId:{assignments:[{signal,value}]}},
    checkpoints:{cpId:{preconditionRefs?, sourceAnchorRefs?, checker?}}}.
    driver requires clockingBlock, resetSignal, resetActive, validSignal, readySignal,
    timeoutCycles and fields. checker requires clockingBlock, resetSignal, resetActive, offset, inputsStable,
    unknownPolicy, antecedent/result binary terms. expectedMapped and timingMapped
    explicitly attest the translation; without them the checkpoint remains unmapped.
    Returns a GenerationResult-like dict."""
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

    action_text_sids, mapped_checks = set(), set()
    for st in stimuli:
        sid = st.get("id")
        if not _ident(item_type):
            needs_input.append(dict(stimulusRef=sid, reason="sequence_item type binding missing"))
            unconverted.append(dict(stimulusRef=sid, text=st.get("action")))
            action_text_sids.add(sid)
            continue
        stimulus_binding = stim_bind.get(sid) or {}
        asg = _assignments(stimulus_binding.get("assignments") if isinstance(stimulus_binding, dict) else None)
        anchors = stimulus_binding.get("sourceAnchorRefs", []) if isinstance(stimulus_binding, dict) else []
        if not reference_list(anchors):
            unsupported.append(dict(stimulusRef=sid, reason="invalid stimulus source anchors"))
            continue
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
                   sourceAnchorRefs=list(anchors)):
            unsupported.append(dict(stimulusRef=sid, reason="generated identifier invalid or colliding"))
    for st in stimuli:
        sid = st.get("id")
        for key in st:
            if key in ("id", "repeat") or (key == "action" and sid in action_text_sids):
                continue
            unconverted.append(dict(stimulusRef=sid, field=key, text=st[key]))
    if stimuli:
        drv_id = "drv_" + re.sub(r"[^A-Za-z0-9_]", "_", str(pattern.get("id")))
        driver = bindings.get("driver")
        driver_text, driver_error = _driver_text(drv_id, item_type, vif_type, driver, stimuli, stim_bind) \
            if driver is not None else (None, None)
        if driver_error:
            needs_input.append(dict(role="driver_adapter", reason=driver_error))
        add(drv_id, "driver_adapter",
            driver_text or "// STUB: driver protocol/clocking/handshake unresolved; not executable",
            "draft" if driver_text else "stub",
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
        checker = (cp_bind[cid] or {}).get("checker")
        if checker is not None:
            name = _name("chk_", cid)
            text, error = _checker_text(name, vif_type, checker, obs) if name else (None, "invalid checker name")
            if error:
                reject(unsupported, error)
                continue
            if not add(name, "checker", text, "draft", checkpointRef=cid, stimulusRef=cp["stimulusRef"],
                       checkpointPreconditionRefs=pre, observationRefs=obs,
                       obligationRefs=list(cp.get("obligationRefs", [])), sourceAnchorRefs=anchors):
                reject(unsupported, "generated identifier invalid or colliding")
                continue
            covered = {term["signal"] for term in checker["result"]}
            if checker.get("expectedMapped") is True and checker.get("timingMapped") is True and set(obs) <= covered:
                mapped_checks.add(cid)
            continue
        sample = "".join(f"    // observe {o}\n" for o in obs)
        mon = _name("mon_", cid)
        text = (f"class {mon} extends uvm_monitor;\n  virtual {vif_type} vif;\n  task run_phase(uvm_phase phase);\n"
                f"    // sample at each applicable edge; check is not implemented here\n{sample}  endtask\nendclass")
        if not add(mon, "monitor_adapter", text, "draft", checkpointRef=cid, stimulusRef=cp["stimulusRef"],
                   checkpointPreconditionRefs=pre, observationRefs=obs,
                   obligationRefs=list(cp.get("obligationRefs", [])), sourceAnchorRefs=anchors):
            reject(unsupported, "generated identifier invalid or colliding")

    drafted = {a["sourceMap"]["checkpointRef"] for a in artifacts if a["role"] in ("monitor_adapter", "checker")}
    for cp in pattern.get("expected", []):
        cid = cp.get("id")
        if cid in mapped_checks:
            continue
        unconverted.append(dict(checkpointRef=cid, field="expected", text=cp.get("expected")))
        if cid in drafted:
            unconverted.append(dict(checkpointRef=cid, field="timing", text=cp.get("timing")))
        else:
            unconverted += [dict(checkpointRef=cid, field="observables", text=o) for o in cp.get("observables", [])]
    unconverted += precondition_text_entries(pattern)
    mapped = mapped_checks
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
                             "driver requires explicit ready/valid clocking bindings; otherwise it is a stub",
                             "checker requires an existing virtual interface and clocking block; no coverage generated",
                             "existing UVM environment/factory/sequencer not resolved"])
