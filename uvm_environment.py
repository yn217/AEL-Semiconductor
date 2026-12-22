"""UVM role traces and checkpoints (docs/55 9.3). Static items give candidates only; runtime facts need a run on the same profile."""

ROLES = ("setup", "stimulus", "observe", "check", "cover")
SEQ_CALLS = {"start_item", "finish_item", "start", "get_next_item", "item_done"}
ANALYSIS_WRITES = {"write"}
CHECK_NAME_HINTS = ("compare", "predict", "expected", "check")


def _class_role(items):
    roles = {}
    for r in items:
        if r.get("kind") == "class":
            roles[".".join(filter(None, (r.get("scope", ""), r["name"])))] = r.get("role")
    return roles


def _owner(scope, roles):
    parts = scope.split(".")
    for n in range(len(parts), 0, -1):
        key = ".".join(parts[:n])
        if key in roles:
            return key, roles[key]
    return None, None


def _entry(row, how):
    return dict(name=row.get("name", ""), scope=row.get("scope", ""), kind=row["kind"],
                span=row.get("span"), basis=how)


def _run_facts(run, profile):
    """Return (facts, diagnostics). Runs for another profile are never mixed in."""
    if run is None:
        return None, []
    if profile is None or run.get("profile") != profile:
        return None, [dict(code="profile_mismatch", runId=run.get("runId"),
                           expected=profile, actual=run.get("profile"))]
    if not run.get("runId"):
        return None, [dict(code="run_without_id")]
    return run, []


def build_traces(items, profile=None, run=None):
    roles = _class_role(items)
    traces = {r: [] for r in ROLES}
    for row in items:
        owner, role = _owner(row.get("scope", ""), roles)
        if row.get("kind") == "class":
            continue
        kind, cat, name = row["kind"], row.get("category"), row.get("name", "")
        short = name.split(".")[-1].split("::")[-1]
        if kind in ("covergroup", "coverpoint"):
            traces["cover"].append(_entry(row, "syntax"))
        elif cat == "config" or cat == "factory" or (cat == "phase" and short in ("build_phase", "connect_phase")):
            traces["setup"].append(_entry(row, "syntax"))
        elif kind in ("task", "function") and short in ("build_phase", "connect_phase"):
            traces["setup"].append(_entry(row, "syntax"))
        elif cat == "sequence" and short in SEQ_CALLS:
            traces["stimulus"].append(_entry(row, "syntax"))
        elif role == "uvm_monitor" and (cat == "analysis" and short in ANALYSIS_WRITES):
            traces["observe"].append(_entry(row, "syntax"))
        elif role == "uvm_scoreboard" and kind in ("task", "function") and short != "new":
            traces["check"].append(_entry(row, "syntax"))
    facts, diags = _run_facts(run, profile)
    return dict(traces=traces, run=facts and facts["runId"], profile=profile, diagnostics=diags)


def _unknown(reason):
    return dict(status="unknown", reason=reason)


def build_checkpoints(items, profile=None, run=None):
    """Individual checkpoints: driver handshake, monitor sample time, scoreboard compare/expected."""
    roles = _class_role(items)
    facts, diags = _run_facts(run, profile)
    out = []
    for qn, role in sorted(roles.items()):
        if role == "uvm_driver":
            calls = {r["name"].split(".")[-1]: r for r in items
                     if r["kind"] == "call" and r.get("category") == "sequence"
                     and _owner(r["scope"], roles)[0] == qn}
            static = [n for n in ("get_next_item", "item_done") if n in calls]
            seen = [h for h in (facts or {}).get("handshakes", []) if h.get("driver") == qn]
            out.append(dict(checkpoint="driver_handshake", component=qn,
                            staticCalls=static,
                            status="observed" if seen else "unverified",
                            observed=seen or None,
                            reason=None if seen else "static calls do not prove an actual handshake; no run evidence"))
        elif role == "uvm_monitor":
            samples = [s for s in (facts or {}).get("samples", []) if s.get("monitor") == qn]
            out.append(dict(checkpoint="monitor_sample", component=qn,
                            sampleTime=samples[0].get("sampleEvent") if samples else None,
                            **(dict(status="observed") if samples else _unknown("sample time not in source or run"))))
        elif role == "uvm_scoreboard":
            funcs = [r for r in items if r["kind"] in ("task", "function") and _owner(r["scope"], roles)[0] == qn
                     or r["kind"] in ("task", "function") and r.get("scope") == qn]
            hints = {h: [r["name"] for r in funcs if h in r["name"].lower()] for h in CHECK_NAME_HINTS}
            declared = (facts or {}).get("scoreboards", {}).get(qn, {})
            for cp, key, hint in (("scoreboard_compare", "compareFunction", "compare"),
                                  ("scoreboard_expected", "expectedGeneration", "predict")):
                if declared.get(key):
                    out.append(dict(checkpoint=cp, component=qn, status="observed", value=declared[key]))
                else:
                    cands = hints[hint] + (hints["expected"] if cp == "scoreboard_expected" else [])
                    out.append(dict(checkpoint=cp, component=qn, status="candidate" if cands else "unknown",
                                    candidates=sorted(set(cands)),
                                    reason="name-based candidate only; not confirmed" if cands
                                    else "no spec/run basis for the function"))
    return dict(checkpoints=out, diagnostics=diags)


def configuration(profile=None, run=None):
    """active/passive and factory override depend on profile/run; otherwise unknown."""
    facts, diags = _run_facts(run, profile)
    if facts is None:
        return dict(activeMode=_unknown("requires a run on the selected profile"),
                    factoryOverrides=_unknown("requires a run on the selected profile"), diagnostics=diags)
    return dict(runId=facts["runId"], profile=profile,
                activeMode=facts.get("activeModes") or _unknown("run did not record active/passive"),
                factoryOverrides=facts["factoryOverrides"] if "factoryOverrides" in facts
                else _unknown("run did not record factory overrides"), diagnostics=diags)


def link_pattern(pattern, checkpoints):
    """A pattern links only through required checkpoints; matching sequence names is not evidence."""
    need = pattern.get("requiredCheckpoints") or []
    if not need:
        return _unknown("pattern lists no checkpoints" + ("; sequence name match ignored" if pattern.get("sequenceName") else ""))
    by = {c["checkpoint"]: c for c in checkpoints}
    states = {n: by.get(n, _unknown("checkpoint absent"))["status"] for n in need}
    if all(s == "observed" for s in states.values()):
        return dict(status="observed", checkpoints=states)
    return dict(status="unverified" if any(s != "unknown" for s in states.values()) else "unknown", checkpoints=states)
