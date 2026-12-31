"""docs/55 9.2: UVM environment index and checks on top of the bounded static uvm_adapter inventory.

Static facts, candidates and run-manifest observations stay separate. Anything the source or the
manifest does not establish is reported as "unknown", never as a definite absence.

Also holds the UVM environment view model (docs/55 9.4): build_static/static_tree/build_runtime/component_detail.
Its run manifest shape is interim and unreviewed; the formal schema is pending contract review (docs/55 section 8).
"""
import hashlib
import re
from bisect import bisect_right

import uvm_adapter

UNKNOWN = "unknown"
CREATE_NAME = re.compile(r"^(?P<type>[A-Za-z_][\w:]*?)::type_id::create$")
PORT_DECL = re.compile(r"\b(uvm_analysis_(?:port|export|imp)|uvm_(?:blocking_)?(?:put|get)_imp)\s*(?:#\s*\(([^;]*?)\))?\s+([A-Za-z_]\w*)\s*;")
FIELD_DECL = re.compile(r"(?:^|(?<=;))\s*(?:(?:rand|randc|local|protected|static|const|var|virtual)\s+)*"
                        r"(?P<type>[A-Za-z_][\w:]*(?:\s*#\s*\([^;]*?\))?)\s+(?P<names>[A-Za-z_]\w*[^;()]*);")
NOT_A_TYPE = {"return", "import", "typedef", "class", "extends", "package", "module", "endclass", "end", "else", "begin", "export"}
VIRTUAL_DECL = re.compile(r"(?<![\w.])virtual\s+(?:interface\s+)?(?P<type>[A-Za-z_]\w*)\s+(?P<name>[A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*[;,=]")
OVERRIDE_CALL =re.compile(r"set_(type|inst)_override(_by_type)?\s*\(")
STRING = re.compile(r'"((?:\\.|[^"\\])*)"')
CREATE = re.compile(r"([A-Za-z_]\w*)\s*(?:#\s*\([^)]*\))?\s*::\s*type_id\s*::\s*create\s*\(")
REGISTRATION = {"uvm_component_utils": "component", "uvm_object_utils": "object",
                "uvm_component_utils_begin": "component", "uvm_object_utils_begin": "object",
                "uvm_component_param_utils": "component", "uvm_object_param_utils": "object"}
DIAGNOSTIC_KINDS = ("connection_type_mismatch", "required_monitor_unobserved", "checker_not_reached",
                    "monitor_connection_unknown", "monitor_unconnected", "manifest_run_mismatch",
                    "manifest_snapshot_mismatch", "manifest_profile_mismatch", "manifest_not_run", "manifest_demo")


def _text(lines, span):
    a, b = span["startLine"] - 1, span["endLine"] - 1
    if a == b:
        return lines[a][span["startColumn"] - 1:span["endColumn"] - 1]
    parts = [lines[a][span["startColumn"] - 1:]] + lines[a + 1:b] + [lines[b][:span["endColumn"] - 1]]
    return "\n".join(parts)


def _args(call):
    """Top-level argument strings of the outermost call parentheses in `call`."""
    start = next((m.start() for m in re.finditer(r"\(", call) if not call[:m.start()].rstrip().endswith("#")), -1)
    if start < 0:
        return None
    depth, quoted, args, cur = 0, False, [], []
    for i in range(start, len(call)):
        ch = call[i]
        if quoted:
            cur.append(ch)
            quoted = ch != '"' or call[i - 1] == "\\"
            continue
        if ch == '"':
            quoted = True
        elif ch in "([{":
            depth += 1
            if depth == 1:
                continue
        elif ch in ")]}":
            depth -= 1
            if depth == 0:
                args.append("".join(cur).strip())
                return [a for a in args if a != ""] if len(args) == 1 else args
        elif ch == "," and depth == 1:
            args.append("".join(cur).strip())
            cur = []
            continue
        cur.append(ch)
    return None


def _literal(arg):
    m = STRING.fullmatch(arg.strip()) if arg else None
    return m.group(1) if m else None


def _strip_comments(text):
    # Preserve quoted strings and source coordinates, including comment markers in literals.
    tokens = r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/'
    def replace(match):
        value = match.group(0)
        return value if value.startswith('"') else re.sub(r"[^\r\n]", " ", value)
    return re.sub(tokens, replace, text, flags=re.S)


def _span_index(rows):
    """Find the innermost enclosing span without scanning unrelated declarations."""
    def start(span):
        return span['startLine'], span['startColumn']
    def end(span):
        return span['endLine'], span['endColumn']
    ordered = sorted(rows, key=lambda row: start(row['span']))
    starts, maxima = [], []
    for row in ordered:
        starts.append(start(row['span']))
        maxima.append(max(maxima[-1], end(row['span'])) if maxima else end(row['span']))
    def enclosing(span):
        i = bisect_right(starts, start(span)) - 1
        target = end(span)
        while i >= 0 and maxima[i] >= target:
            if end(ordered[i]['span']) >= target:
                return ordered[i]
            i -= 1
        return None
    return enclosing


def _first_param(params):
    if not params:
        return None
    depth, cur = 0, []
    for ch in params:
        depth += ch in "(#"
        depth -= ch == ")"
        if ch == "," and not depth:
            break
        cur.append(ch)
    return "".join(cur).strip() or None


def analyze(inventory, source_text, manifest=None, run_id=None, required_monitors=(), checkers=(),
            snapshot_id=None, profile=None, source=None, approval=None):
    """Index and check one adapter inventory. `source_text` must be the text `inventory` was built from.
    source/approval describe where the text came from and whether it is approved; unknown when not given.

    manifest: optional dict {runId, snapshotId, profile, status, demo, components[{path,declaredClass,
    actualClass}], connections[{from,to,transactionType}], observedMonitors[], reachedCheckers[],
    connectionsComplete}. When snapshot_id/profile are given the manifest must carry the same values;
    a missing or different value, status "not_run" or demo=True keeps the manifest out of the result.
    """
    lines = source_text.splitlines()
    clean = _strip_comments(source_text).splitlines()
    items = inventory["items"]
    classes = [r for r in items if r["kind"] == "class"]
    enclosing_class = _span_index(classes)
    def owner(span):
        row = enclosing_class(span)
        return row['name'] if row else ''

    index = dict(classes=[], phases=[], sequences=[], tasks=[], fields=[])
    spans = dict(build_create=[], connect=[], factory_registration=[], factory_override=[],
                 config_set=[], config_get=[], analysis_port=[], analysis_export=[], analysis_imp=[])
    for c in classes:
        index["classes"].append(dict(name=c["name"], base=c["base"], role=c.get("role"), span=c["span"]))
        if c.get("role") in ("uvm_sequence", "uvm_reg_sequence"):
            index["sequences"].append(dict(name=c["name"], span=c["span"]))
    for r in items:
        if r["kind"] in ("task", "function"):
            cls = r["scope"].split(".")[-1] if r["scope"] else ""
            row = dict(name=r["name"], class_=cls, span=r["span"])
            if r["name"].endswith("_phase"):
                index["phases"].append(row)
            if r["kind"] == "task":
                index["tasks"].append(row)
    enclosing_routine = _span_index(r for r in items if r['kind'] in ('task', 'function'))
    for line_no, line in enumerate(clean, 1):
        for m in FIELD_DECL.finditer(line):
            if m.group("type").split("#")[0].split("::")[0] in NOT_A_TYPE or PORT_DECL.search(m.group(0)):
                continue
            span = dict(startLine=line_no, startColumn=m.start() + 1, endLine=line_no, endColumn=m.end() + 1)
            if enclosing_routine(span) or not enclosing_class(span):
                continue
            for name in re.findall(r"([A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*(?:=[^,;]*)?(?:,|;)", m.group("names") + ";"):
                index["fields"].append(dict(name=name, class_=owner(span), type=m.group("type").strip(), span=span))
    ports = {}
    for line_no, line in enumerate(clean, 1):
        for m in PORT_DECL.finditer(line):
            kind = m.group(1)
            key = "analysis_port" if kind.endswith("_port") else "analysis_export" if kind.endswith("_export") else "analysis_imp"
            span = dict(startLine=line_no, startColumn=m.start() + 1, endLine=line_no, endColumn=m.end() + 1)
            txn = _first_param(m.group(2))
            row = dict(name=m.group(3), portKind=kind, transactionType=txn, class_=owner(span), span=span)
            spans[key].append(row)
            index["fields"].append(dict(name=row["name"], class_=row["class_"], type=kind, span=span))
            ports.setdefault(row["name"], []).append(row)

    overrides, creates, sets, gets, connects = [], [], [], [], []
    for r in items:
        if r["kind"] == "macro" and r["category"] == "registration" and r["name"] in REGISTRATION:
            spans["factory_registration"].append(dict(name=r["name"], class_=r["scope"].split(".")[-1], span=r["span"],
                                                      argument=r["arguments"].strip("() ")))
        if r["kind"] != "call":
            continue
        text = _text(lines, r["span"])
        scope_leaf = r["scope"].split(".")[-1]
        owner_cls = r["scope"].split(".")[-2] if r["scope"].count(".") else ""
        name = r["name"]
        args = _args(text)
        if r["category"] == "factory" and OVERRIDE_CALL.search(name + "("):
            req = rep = None
            prefix = re.match(r"\s*([A-Za-z_]\w*)\s*(?:#\s*\([^)]*\))?\s*::\s*type_id\s*::", name)
            if prefix and args is not None and len(args) >= 1:
                req, rep = prefix.group(1) + "::get_type()", args[0]
            elif args is not None and len(args) >= 2:
                req, rep = args[0], args[1]
            m = re.search(r"set_(type|inst)_override(_by_type)?", name)
            row = dict(requestedType=_type_name(req), replacementType=_type_name(rep), instance=args[1 if prefix else 2] if m.group(1) == "inst" and args and len(args) > (1 if prefix else 2) else None,
                       registrationOrder=len(overrides), span=r["span"], class_=owner_cls)
            overrides.append(row)
            spans["factory_override"].append(row)
        elif r["category"] == "factory" and name.endswith("create") and scope_leaf == "build_phase":
            m = CREATE.search(text)
            row = dict(requestedType=m.group(1) if m else None, instanceName=_literal(args[0]) if args else None,
                       class_=owner_cls, span=r["span"], static_unique=bool(m))
            creates.append(row)
            spans["build_create"].append(row)
        elif r["category"] == "config" and name.endswith("::set"):
            row = dict(fieldName=_literal(args[2]) if args and len(args) >= 4 else None,
                       scopePattern=_literal(args[1]) if args and len(args) >= 4 else None,
                       valueType=_cfg_type(name), span=r["span"], class_=owner_cls)
            sets.append(row)
            spans["config_set"].append(row)
        elif r["category"] == "config" and name.endswith("::get"):
            row = dict(fieldName=_literal(args[2]) if args and len(args) >= 4 else None,
                       scopePattern=_literal(args[1]) if args and len(args) >= 4 else None,
                       valueType=_cfg_type(name), span=r["span"], class_=owner_cls)
            gets.append(row)
            spans["config_get"].append(row)
        elif scope_leaf == "connect_phase" and name.endswith(".connect") and args is not None and len(args) == 1:
            row = dict(fromExpr=name[:-len(".connect")], toExpr=args[0], span=r["span"], class_=owner_cls)
            connects.append(row)
            spans["connect"].append(row)

    virtual_ifs = []
    for line_no, line in enumerate(clean, 1):
        for m in VIRTUAL_DECL.finditer(line):
            span = dict(startLine=line_no, startColumn=m.start() + 1, endLine=line_no, endColumn=m.end() + 1)
            if enclosing_routine(span) or not enclosing_class(span):
                continue
            virtual_ifs.append(dict(name=m.group("name"), type=m.group("type"), class_=owner(span), span=span,
                                    basis="declaration"))
    for s in sets:
        if s["fieldName"] and s["valueType"] and s["valueType"].startswith("virtual "):
            virtual_ifs.append(dict(name=s["fieldName"], type=s["valueType"][len("virtual "):].strip(), class_=s["class_"],
                                    span=s["span"], basis="config_db_set"))
    index["virtualInterfaces"] = virtual_ifs

    candidates = dict(factory=[], config=[])
    for c in creates:
        if not c["requestedType"]:
            candidates["factory"].append(dict(span=c["span"], requestedType=None, candidates=[], status="unknown"))
            continue
        reps = [o for o in overrides if o["requestedType"] == c["requestedType"]]
        types = sorted({o["replacementType"] for o in reps if o["replacementType"]})
        if any(o["replacementType"] is None for o in reps):
            status = "unknown"
        elif not reps:
            status = "unique"
            types = [c["requestedType"]]
        else:
            # override conditions (instance path, order) are run-time; do not pick one.
            status = "candidates"
            types = sorted({c["requestedType"], *types})
        candidates["factory"].append(dict(span=c["span"], requestedType=c["requestedType"], candidates=types, status=status))
    for g in gets:
        if g["fieldName"] is None:
            candidates["config"].append(dict(span=g["span"], fieldName=None, setSpans=[], status="unknown"))
            continue
        matching = [s for s in sets if s["fieldName"] == g["fieldName"]
                    and (not s["valueType"] or not g["valueType"] or s["valueType"] == g["valueType"])]
        dynamic = [s for s in sets if s["fieldName"] is None]
        status = "unknown" if dynamic or not matching else "unique" if len(matching) == 1 else "candidates"
        candidates["config"].append(dict(span=g["span"], fieldName=g["fieldName"],
                                         setSpans=[s["span"] for s in matching], status=status,
                                         resolved=False))

    diagnostics, connection_rows = [], []
    def port_of(expr):
        rows = ports.get(expr.split(".")[-1].strip().split("[")[0], [])
        return rows[0] if len(rows) == 1 else None
    for c in connects:
        src, dst = port_of(c["fromExpr"]), port_of(c["toExpr"])
        row = dict(fromExpr=c["fromExpr"], toExpr=c["toExpr"], span=c["span"], quality="static",
                   transactionType=src["transactionType"] if src else None)
        connection_rows.append(row)
        if src and dst and src["transactionType"] and dst["transactionType"] and \
           re.sub(r"\s+", "", src["transactionType"]) != re.sub(r"\s+", "", dst["transactionType"]):
            diagnostics.append(dict(kind="connection_type_mismatch", span=c["span"],
                                    fromType=src["transactionType"], toType=dst["transactionType"], status="error"))

    m_components, m_connections, manifest_used = [], [], False
    if manifest is not None:
        if run_id is not None and manifest.get("runId") != run_id:
            diagnostics.append(dict(kind="manifest_run_mismatch", expectedRunId=run_id,
                                    manifestRunId=manifest.get("runId"), status="error"))
        elif not manifest.get("runId"):
            diagnostics.append(dict(kind="manifest_run_mismatch", expectedRunId=run_id,
                                    manifestRunId=None, status="unknown"))
        elif _manifest_scope_diagnostics(manifest, snapshot_id, profile, diagnostics):
            pass
        else:
            manifest_used = True
            m_components = [dict(c, runId=manifest["runId"], quality="observed") for c in manifest.get("components", [])]
            m_connections = [dict(c, runId=manifest["runId"], quality="observed") for c in manifest.get("connections", [])]
            for c in m_connections:
                a, b = c.get("fromType"), c.get("toType")
                if a and b and a != b:
                    diagnostics.append(dict(kind="connection_type_mismatch", runId=manifest["runId"],
                                            fromType=a, toType=b, status="error", source="manifest"))

    observed = set(manifest.get("observedMonitors", [])) if manifest_used and "observedMonitors" in manifest else None
    reached = set(manifest.get("reachedCheckers", [])) if manifest_used and "reachedCheckers" in manifest else None
    complete_conn = manifest_used and manifest.get("connectionsComplete") is True
    for mon in required_monitors:
        if observed is None:
            diagnostics.append(dict(kind="required_monitor_unobserved", monitor=mon, status="unknown",
                                    reason="no manifest observation for this run"))
        elif mon not in observed:
            diagnostics.append(dict(kind="required_monitor_unobserved", monitor=mon, status="error", runId=manifest["runId"]))
        def endpoint_has_monitor(endpoint):
            return isinstance(endpoint, str) and (endpoint == mon or endpoint.startswith(mon + ".")
                                                 or ("." + mon + ".") in ("." + endpoint + "."))
        static_hit = any(endpoint_has_monitor(c[k]) for c in connects for k in ("fromExpr", "toExpr"))
        manifest_hit = any(endpoint_has_monitor(c.get(k)) for c in m_connections for k in ("from", "to"))
        if manifest_hit or static_hit:
            continue
        complete = manifest_used and manifest.get("connectionsComplete") is True
        diagnostics.append(dict(kind="monitor_unconnected" if complete else "monitor_connection_unknown", monitor=mon,
                                status="error" if complete else "unknown",
                                reason="manifest declares connections complete" if complete else
                                       "no static connect found; dynamic wiring or missing information is not excluded"))
    for chk in checkers:
        if reached is None:
            diagnostics.append(dict(kind="checker_not_reached", checker=chk, status="unknown",
                                    reason="no manifest observation for this run"))
        elif chk not in reached:
            diagnostics.append(dict(kind="checker_not_reached", checker=chk, status="error", runId=manifest["runId"]))

    actual = []
    for comp in m_components:
        declared, act = comp.get("declaredClass"), comp.get("actualClass")
        actual.append(dict(path=comp.get("path"), runId=comp["runId"], declaredClass=declared, actualClass=act,
                           overridden=bool(act and declared and act != declared),
                           status="observed" if act else "unknown"))
    role_of = {c["name"]: c.get("role") for c in classes}
    checker_links = []
    for c in connects:
        dst = port_of(c["toExpr"])
        if dst and role_of.get(dst["class_"]) == "uvm_scoreboard":
            src = port_of(c["fromExpr"])
            checker_links.append(dict(fromExpr=c["fromExpr"], toExpr=c["toExpr"], checker=dst["class_"],
                                      fromClass=src["class_"] if src else None, span=c["span"],
                                      quality="static_candidate"))
    stimulus_links = [dict(sequence=s["name"], span=s["span"], quality="static_candidate",
                           driver=UNKNOWN, reason="sequence-to-driver binding is a run-time fact")
                      for s in index["sequences"]]
    artifact = dict(digest="sha256:" + hashlib.sha256(source_text.encode("utf8")).hexdigest(),
                    source=source or UNKNOWN, approval=approval or UNKNOWN)
    return dict(level="syntax_only", artifact=artifact, index=index, spans=spans, candidates=candidates,
                checkerLinks=checker_links, stimulusLinks=stimulus_links,
                connections=connection_rows, runtime=dict(used=manifest_used, components=actual, connections=m_connections,
                                               reconciliation=_reconcile(connects, m_connections, complete_conn) if manifest_used else []),
                diagnostics=diagnostics)


def _manifest_scope_diagnostics(manifest, snapshot_id, profile, diagnostics):
    """Append diagnostics and return True when the manifest must not be used as observed evidence."""
    blocked = False
    for want, key, kind in ((snapshot_id, "snapshotId", "manifest_snapshot_mismatch"),
                            (profile, "profile", "manifest_profile_mismatch")):
        if want is None:
            continue
        got = manifest.get(key)
        if got != want:
            diagnostics.append(dict(kind=kind, expected=want, actual=got, runId=manifest.get("runId"),
                                    status="error" if got else "unknown"))
            blocked = True
    if manifest.get("status") == "not_run":
        diagnostics.append(dict(kind="manifest_not_run", runId=manifest.get("runId"), status="unknown"))
        blocked = True
    if manifest.get("demo") is True:
        diagnostics.append(dict(kind="manifest_demo", runId=manifest.get("runId"), status="unknown"))
        blocked = True
    return blocked


def _reconcile(static_connects, m_connections, complete):
    """Pair run connections with static connect calls by port path tail. Unmatched runtime wiring is not an error."""
    def hit(path, expr):
        return bool(path) and (path == expr or path.endswith("." + expr))
    rows, matched = [], set()
    for i, mc in enumerate(m_connections):
        found = [j for j, sc in enumerate(static_connects) if hit(mc.get("from"), sc["fromExpr"]) and hit(mc.get("to"), sc["toExpr"])]
        matched.update(found)
        rows.append(dict(source="runtime", fromPath=mc.get("from"), toPath=mc.get("to"),
                         status="matched" if found else "runtime_only",
                         staticSpans=[static_connects[j]["span"] for j in found]))
    for j, sc in enumerate(static_connects):
        if j not in matched:
            rows.append(dict(source="static", fromExpr=sc["fromExpr"], toExpr=sc["toExpr"], span=sc["span"],
                             status="not_observed" if complete else UNKNOWN))
    return rows


def _type_name(arg):
    if not arg:
        return None
    m = re.match(r"\s*([A-Za-z_]\w*)\s*(?:#\s*\([^)]*\))?\s*::\s*get_type\s*\(\s*\)\s*$", arg)
    return m.group(1) if m else None


def _cfg_type(name):
    m = re.search(r"uvm_(?:config|resource)_db\s*#\s*\(([^)]*)\)", name)
    return m.group(1).strip() if m else None


# UVM role traces and checkpoints (docs/55 9.3). Static items give candidates only; runtime facts need a run on the same profile.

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


def _run_facts(run, profile, snapshot=None):
    """Return (facts, diagnostics). Runs for another profile or snapshot are never mixed in."""
    if run is None:
        return None, []
    if profile is None or run.get("profile") != profile:
        return None, [dict(code="profile_mismatch", runId=run.get("runId"),
                           expected=profile, actual=run.get("profile"))]
    if not run.get("runId"):
        return None, [dict(code="run_without_id")]
    if run.get("status") == "not_run" or run.get("demo") is True:
        return None, [dict(code="run_not_executed", runId=run["runId"])]
    if snapshot is not None and run.get("snapshotId") != snapshot:
        return None, [dict(code="snapshot_mismatch", runId=run["runId"],
                           expected=snapshot, actual=run.get("snapshotId"))]
    return run, []


def build_traces(items, profile=None, run=None, snapshot=None):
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
        elif cat in ("config", "factory") and role != "uvm_sequence":
            traces["setup"].append(_entry(row, "syntax"))
        elif cat == "phase" and short in ("build_phase", "connect_phase"):
            traces["setup"].append(_entry(row, "syntax"))
        elif kind in ("task", "function") and short in ("build_phase", "connect_phase"):
            traces["setup"].append(_entry(row, "syntax"))
        elif cat == "sequence" and short in SEQ_CALLS:
            traces["stimulus"].append(_entry(row, "syntax"))
        elif role == "uvm_monitor" and (cat == "analysis" and short in ANALYSIS_WRITES):
            traces["observe"].append(_entry(row, "syntax"))
        elif role == "uvm_scoreboard" and kind in ("task", "function") and short != "new":
            traces["check"].append(_entry(row, "syntax"))
    facts, diags = _run_facts(run, profile, snapshot)
    return dict(traces=traces, run=facts and facts["runId"], profile=profile, diagnostics=diags)


def _unknown(reason):
    return dict(status="unknown", reason=reason)


def build_checkpoints(items, profile=None, run=None, snapshot=None):
    """Individual checkpoints: driver handshake, monitor sample time, scoreboard compare/expected."""
    roles = _class_role(items)
    spans = {".".join(filter(None, (r.get("scope", ""), r["name"]))): r.get("span")
             for r in items if r["kind"] == "class"}
    facts, diags = _run_facts(run, profile, snapshot)
    calls_by_driver, methods, handshakes, samples = {}, {}, {}, {}
    for row in items:
        kind = row["kind"]
        if kind == "call" and row.get("category") == "sequence":
            owner, role = _owner(row["scope"], roles)
            if role == "uvm_driver":
                calls_by_driver.setdefault(owner, set()).add(row["name"].split(".")[-1])
        elif kind in ("task", "function"):
            owner, role = _owner(row["scope"], roles)
            if role == "uvm_scoreboard":
                methods.setdefault(owner, []).append(row)
    for event in (facts or {}).get("handshakes", []):
        if event.get("cycles"):
            handshakes.setdefault(event.get("driver"), []).append(event)
    for sample in (facts or {}).get("samples", []):
        if sample.get("sampleEvent"):
            samples.setdefault(sample.get("monitor"), set()).add(sample["sampleEvent"])
    out = []
    for qn, role in sorted(roles.items()):
        if role == "uvm_driver":
            calls = calls_by_driver.get(qn, ())
            static = [n for n in ("get_next_item", "item_done") if n in calls]
            seen = handshakes.get(qn)
            out.append(dict(checkpoint="driver_handshake", component=qn,
                            staticCalls=static,
                            status="observed" if seen else "unverified",
                            observed=seen or None,
                            reason=None if seen else "static calls do not prove an actual handshake; no run evidence"))
        elif role == "uvm_monitor":
            times = sorted(samples.get(qn, ()))
            if len(times) == 1:
                out.append(dict(checkpoint="monitor_sample", component=qn, sampleTime=times[0], status="observed"))
            elif times:
                out.append(dict(checkpoint="monitor_sample", component=qn, sampleTime=None, candidates=times,
                                **_unknown("conflicting sample times in run evidence")))
            else:
                out.append(dict(checkpoint="monitor_sample", component=qn, sampleTime=None,
                                **_unknown("sample time not in source or run")))
        elif role == "uvm_scoreboard":
            funcs = methods.get(qn, ())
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
    for c in out:
        c["source"] = spans.get(c["component"])
    return dict(checkpoints=out, diagnostics=diags)


def configuration(profile=None, run=None, snapshot=None):
    """active/passive and factory override depend on profile/run; otherwise unknown."""
    facts, diags = _run_facts(run, profile, snapshot)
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
    by = {}
    for c in checkpoints:
        by.setdefault(c["checkpoint"], []).append(c)
    states = {}
    for n in need:
        matches = by.get(n, [])
        if pattern.get("component"):
            matches = [c for c in matches if c.get("component") == pattern["component"]]
        states[n] = matches[0]["status"] if len(matches) == 1 else "unknown"
    if all(s == "observed" for s in states.values()):
        return dict(status="observed", checkpoints=states)
    return dict(status="unverified" if any(s != "unknown" for s in states.values()) else "unknown", checkpoints=states)


def pattern_trace(pattern, checkpoints, profile):
    """Map canonical expected checkpoints to explicit run bindings, without inferring PASS."""
    if profile not in pattern.get("profiles", ()):
        return dict(patternId=pattern.get("id"), status="not_applicable", checkpoints=[])
    bindings = {}
    for row in checkpoints:
        if row.get("patternId") == pattern.get("id") and row.get("checkpointId"):
            bindings.setdefault(row["checkpointId"], []).append(row)
    rows = []
    for expected in pattern.get("expected", ()):
        matches = bindings.get(expected["id"], [])
        rows.append(dict(checkpointId=expected["id"], stimulusRef=expected["stimulusRef"],
                         timing=expected["timing"], observables=expected["observables"],
                         bindings=matches, status="linked" if len(matches) == 1 else "unknown"))
    return dict(patternId=pattern.get("id"), status="linked" if rows and all(
        row["status"] == "linked" for row in rows) else "unknown", checkpoints=rows)


def build_static(items):
    """Static class/construction/connection candidates from uvm_adapter rows. Never runtime facts."""
    classes = {}
    for row in items:
        if row["kind"] == "class":
            qualified = ".".join(filter(None, (row["scope"], row["name"])))
            classes[qualified] = dict(id=qualified, name=row["name"], base=row.get("base", ""),
                                      role=row.get("role"), span=row["span"], phases=[])
    by_name = {}
    for entry in classes.values():
        by_name.setdefault(entry["name"], []).append(entry)
    def owner(scope):
        parts = scope.split(".")
        for end in range(len(parts), 0, -1):
            if ".".join(parts[:end]) in classes:
                return classes[".".join(parts[:end])]
        return None
    constructions, connections = [], []
    for row in items:
        if row["kind"] == "function" and row["name"].endswith("_phase"):
            cls = classes.get(row["scope"])
            if cls:
                cls["phases"].append(dict(name=row["name"], span=row["span"]))
        elif row["kind"] == "call":
            cls = owner(row["scope"])
            if not cls:
                continue
            match = CREATE_NAME.match(row["name"])
            args = row.get("callArguments", "")
            if match:
                declared = match["type"]
                found = by_name.get(declared.split("::")[-1], [])
                names = STRING.findall(args)
                constructions.append(dict(
                    id="C%d" % (len(constructions) + 1), parent=cls["id"], instanceName=names[0] if names else None,
                    declaredType=declared, declaredClass=found[0]["id"] if len(found) == 1 else None,
                    span=row["span"], quality="static_candidate"))
            elif row["name"].endswith(".connect"):
                connections.append(dict(
                    id="N%d" % (len(connections) + 1), owner=cls["id"], phase=row["scope"].split(".")[-1],
                    fromPort=row["name"][:-len(".connect")], toPort=args.strip()[1:-1].strip() if args.startswith("(") else None,
                    span=row["span"], quality="static_candidate"))
    return dict(level="static_candidate", classes=classes, constructions=constructions, connections=connections)


def static_tree(static):
    """Candidate hierarchy by class. A cycle or an unresolved type is marked, not followed."""
    children = {}
    for c in static["constructions"]:
        children.setdefault(c["parent"], []).append(c)
    constructed = {c["declaredClass"] for c in static["constructions"] if c["declaredClass"]}
    def expand(class_id, name, trail):
        node = dict(classId=class_id, instanceName=name, quality="static_candidate", children=[])
        for c in children.get(class_id, []):
            if c["declaredClass"] is None:
                node["children"].append(dict(classId=None, instanceName=c["instanceName"], declaredType=c["declaredType"],
                                             quality=UNKNOWN, children=[], span=c["span"]))
            elif c["declaredClass"] in trail:
                node["children"].append(dict(classId=c["declaredClass"], instanceName=c["instanceName"],
                                             quality="cycle_not_expanded", children=[], span=c["span"]))
            else:
                child = expand(c["declaredClass"], c["instanceName"], trail | {c["declaredClass"]})
                child["span"] = c["span"]
                node["children"].append(child)
        return node
    return [expand(i, None, {i}) for i in static["classes"] if i in children and i not in constructed]


def build_runtime(static, manifest, run_id, snapshot_id, profile_id):
    """Run-scoped hierarchy. A run is mandatory; a manifest of another run/snapshot/profile is refused."""
    if not run_id:
        raise ValueError("run selection required for runtime information")
    if not isinstance(manifest, dict):
        raise ValueError("run manifest required")
    if manifest.get("status") == "not_run" or manifest.get("demo") is True:
        raise ValueError("manifest is not execution evidence")
    for key, want in (("runId", run_id), ("snapshotId", snapshot_id), ("profileId", profile_id)):
        if manifest.get(key) != want:
            raise ValueError("manifest %s does not match selection" % key)
    components, seen = [], set()
    for raw in manifest.get("components", []):
        path = raw.get("path")
        if not isinstance(path, str) or not path or path in seen:
            raise ValueError("component path missing or duplicated")
        seen.add(path)
        declared, actual = raw.get("declaredClass"), raw.get("actualClass")
        components.append(dict(
            path=path, declaredClass=declared or UNKNOWN, actualClass=actual or UNKNOWN,
            overridden=bool(actual and declared and actual != declared),
            activeMode=raw.get("activeMode") or UNKNOWN, quality="observed"))
    observed = manifest.get("connectionsObserved") is True
    connections = []
    for raw in manifest.get("connections", []):
        src, dst = raw.get("from"), raw.get("to")
        if src and dst:
            connections.append(dict(fromPort=src, toPort=dst, status="observed", candidates=[]))
        else:
            cands = [c for c in static["connections"]
                     if src and (src == c["fromPort"] or src.endswith("." + c["fromPort"]))]
            connections.append(dict(fromPort=src or UNKNOWN, toPort=dst or UNKNOWN, status="unresolved", candidates=cands))
    return dict(runId=run_id, snapshotId=snapshot_id, profileId=profile_id, components=components,
                connections=connections, connectionsObserved=observed,
                connectionsComplete=observed and manifest.get("connectionsComplete") is True,
                checkpoints=[dict(c) for c in manifest.get("checkpoints", []) if c.get("path") in seen])


def component_detail(static, runtime, path):
    """Declared/actual types, connections, phases and checkpoints of one runtime component."""
    comp = next((c for c in runtime["components"] if c["path"] == path), None)
    if comp is None:
        raise KeyError(path)
    cls = static["classes"].get(comp["declaredClass"])
    mine = [c for c in runtime["connections"]
            if c["fromPort"] == path or c["fromPort"].startswith(path + ".")
            or c["toPort"] == path or c["toPort"].startswith(path + ".")]
    if mine:
        link = "observed" if all(c["status"] == "observed" for c in mine) else "unresolved"
    else:
        link = "missing" if runtime.get("connectionsComplete") else UNKNOWN
    return dict(path=path, declaredClass=comp["declaredClass"], actualClass=comp["actualClass"],
                overridden=comp["overridden"], activeMode=comp["activeMode"],
                phases=cls["phases"] if cls else [], connections=mine, connectionState=link,
                checkpoints=[c for c in runtime["checkpoints"] if c["path"] == path],
                source=cls["span"] if cls else None,
                actualSource=static["classes"].get(comp["actualClass"], {}).get("span"),
                actualPhases=static["classes"].get(comp["actualClass"], {}).get("phases", []))
