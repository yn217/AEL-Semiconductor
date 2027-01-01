"""Command-line access to the same local SAEL model as the Workbench."""
import argparse
from collections import deque
import errno
import json
import re
import sqlite3
import sys
from pathlib import Path

from sael.source.source_index import Changed


def parse(argv):
    parser = argparse.ArgumentParser(prog="sael")
    parser.add_argument("--project", type=Path)
    parser.add_argument("--profile")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor", help="check local Python dependencies without opening a project")
    csr_irq = commands.add_parser('csr-interrupt-trace', help='inspect a local read-only CSR/interrupt candidate')
    csr_irq.add_argument('candidate', help='project-relative candidate JSON')
    ref_scoreboard = commands.add_parser('reference-scoreboard', help='read-only docs/64 scoreboard judgement from a project-relative JSON with model, rtlDigests, evidence and runner')
    ref_scoreboard.add_argument('candidate', help='project-relative candidate JSON')
    gap_work = commands.add_parser('gap-draft-work', help='read a page of candidate work for a current gap draft')
    for name in ('case_id', 'expectation_id', 'draft_id'):
        gap_work.add_argument(name)
    gap_work.add_argument('revision', type=int)
    gap_work.add_argument('--offset', type=int, default=0)
    init = commands.add_parser("init", help="create a starter project or register an existing spec/RTL pair")
    init.add_argument("--root", type=Path)
    init.add_argument("--dry-run", action="store_true")
    init.add_argument("--spec", help="Markdown path relative to the project root")
    init.add_argument("--rtl", help="SystemVerilog path relative to the project root")
    init.add_argument("--top", help="top module (default: RTL filename stem)")
    init.add_argument("--no-requirements", action="store_true",
                      help="register sources only; create requirements in the Workbench")
    init.add_argument("--requirement", action="append", default=[], metavar="REQ-ID:FIRST[:LAST]",
                      help="select a specification range, inclusive; repeat for more requirements")
    init.add_argument("--link", action="append", default=[], metavar="REQ-ID:FIRST[:LAST]",
                      help="propose a corresponding RTL range; repeat for disjoint ranges")
    spec_import = commands.add_parser("import-spec", help="preview or import Markdown requirement drafts")
    spec_import.add_argument("--file", action="append", required=True, help="path under a configured specs root")
    spec_import.add_argument("--apply", metavar="PLAN-DIGEST", help="publish the previously previewed plan")
    index = commands.add_parser("index")
    index.add_argument("--full", action="store_true")
    index.add_argument("--dry-run", action="store_true")
    index.add_argument("--snapshot-db", metavar="RELATIVE-PATH",
                       help="build or atomically rebuild the project snapshot index")
    index.add_argument("--combination-db", metavar="RELATIVE-PATH",
                       help="build a new local derived snapshot index; never overwrite an existing file")
    recover = commands.add_parser("cache-recover", help="inspect the generated offset index; stop Workbench before applying")
    recover.add_argument("--apply", action="store_true", help="quarantine a corrupt offset index")
    snapshot_recover = commands.add_parser("snapshot-recover", help="inspect interrupted snapshot build files")
    snapshot_recover.add_argument("index", metavar="RELATIVE-PATH")
    snapshot_recover.add_argument("--apply", action="store_true", help="quarantine interrupted build files")
    snapshot_recover.add_argument("--workbench-stopped", action="store_true", help="confirm Workbench has stopped")
    evaluate = commands.add_parser("eval-condition", help="evaluate a conservative condition; value/unknown/unsupported/error/limit stay distinct (reads no project: --project and --profile are ignored)")
    evaluate.add_argument("condition")
    evaluate.add_argument("--bind", action="append", default=[], metavar="NAME=LITERAL",
                          help="true/false, an integer or a sized literal like 8'b01xx0011 (x/z are four-state)")
    typed = commands.add_parser("eval-typed-expression", help="evaluate a typed AST in an explicit local context")
    typed.add_argument("expression", type=Path, help="TypedExpr JSON file")
    typed.add_argument("context", type=Path, help="EvalContext JSON file")
    typed.add_argument("--snapshot-id", required=True)
    typed.add_argument("--profile-id", required=True)
    typed.add_argument("--types", type=Path, help="JSON map of typeRef to evaluator type tuples")
    typed.add_argument("--function-versions", type=Path, help="JSON map of function name to supported version")
    solver_task = commands.add_parser("solver-task", help="run one resolved, approved solver task JSON (candidate adapter; reads no project: --project and --profile are ignored)")
    solver_task.add_argument("task", type=Path, help="JSON task file with explicit identity, domain and approved assumptions")
    check = commands.add_parser("check")
    check.add_argument("--strict", action="store_true")
    check.add_argument("--rule", action="append")
    check.add_argument("--baseline", type=Path, help="one validated Waiver record")
    check.add_argument("--verify-repeatability", action="store_true",
                       help="compare the report with an independent full local rebuild (mismatch exits 2)")
    gate = commands.add_parser("gate-check", help="run the check on an isolated AI edit candidate (advisory; never applies it)")
    gate.add_argument("manifest", type=Path)
    release = commands.add_parser("release-assess", help="assess a local release scope and evidence; never approves")
    release.add_argument("manifest", help="project-relative release manifest")
    release.add_argument("--reviews", help="project-relative cross-review directory")
    release.add_argument("--history", help="project-relative decision history file")
    release.add_argument("--record", action="store_true", help="append the current Core decision to history")
    inspect = commands.add_parser("inspect")
    inspect.add_argument("entity")
    inspect.add_argument("--field")
    inspect.add_argument("--depth", type=int, default=1)
    inspect.add_argument("--limit", type=int, default=100)
    trace = commands.add_parser("trace")
    trace.add_argument("location", metavar="PATH:LINE[:COLUMN]")
    relocate = commands.add_parser("relocate-anchor", help="find exact-text candidates using a verified old source")
    relocate.add_argument("anchor")
    relocate.add_argument("--baseline", dest="baseline_source", required=True, type=Path,
                          help="old source file matching the anchor snapshot")
    batch = commands.add_parser("relocate-anchors", help="search one artifact for multiple candidate ranges")
    batch.add_argument("artifact")
    batch.add_argument("--baseline", dest="baseline_source", required=True, type=Path)
    batch.add_argument("--anchors", nargs="+", required=True, help="range anchor IDs in the artifact")
    refresh = commands.add_parser("refresh-artifact", help="preview or apply a source hash registration update")
    refresh.add_argument("artifact")
    refresh.add_argument("--reason", required=True)
    refresh.add_argument("--apply", metavar="PLAN-DIGEST")
    contract = commands.add_parser("contract")
    contract.add_argument("path")
    contract.add_argument("--line", type=int)
    coverage = commands.add_parser("coverage", help="report verification completeness by profile")
    reduction = commands.add_parser('pattern-reduction', help='compare local verification patterns without changing them')
    reduction.add_argument('--input', required=True, help='project-relative JSON reduction job')
    diagram_targets = commands.add_parser('diagram-targets', help='find versioned SVG targets for source anchors')
    diagram_targets.add_argument('--diagram', required=True)
    diagram_targets.add_argument('--anchors', nargs='+', required=True)
    authoring_inventory = commands.add_parser('spec-authoring-inventory', help='page the read-only specification source inventory')
    authoring_inventory.add_argument('--artifact', action='append', help='registered specification artifact ID; default all in profile')
    authoring_inventory.add_argument('--offset', type=int, default=0)
    authoring_inventory.add_argument('--limit', type=int, default=100)
    coverage.add_argument("--by", choices=["requirement", "obligation", "pattern"], default="requirement")
    coverage.add_argument("--run", help="select one current evidence run ID")
    combinations = commands.add_parser("combination-check", help="validate a local M2 catalog and case candidate bundle")
    combinations.add_argument("--input", required=True, help="project-relative JSON candidate bundle")
    combinations.add_argument("--table-page", metavar="TABLE_ID", help="include an unapproved decision-table page")
    combinations.add_argument("--start", help="decimal ordinal for --table-page")
    combinations.add_argument("--size", type=int, help="rows for --table-page (1–100)")
    fifo_pair = commands.add_parser('fifo-pair-preview', help='evaluate an explicitly bound sync FIFO pair as a candidate')
    fifo_pair.add_argument('--input', required=True, help='project-relative JSON with case, operations, operationKinds, initialOccupancies and depth')
    decision_run = commands.add_parser("decision-enumerate", help="register or inspect a finite canonical table in an opt-in local queue")
    decision_run.add_argument("--table", required=True, help="canonical DecisionTable ID")
    decision_run.add_argument("--run-id", required=True, help="create or resume this run")
    decision_run.add_argument("--size", type=int, default=100, help="page size, 1–100")
    decision_actions = decision_run.add_mutually_exclusive_group()
    decision_actions.add_argument("--inspect", action="store_true", help="read registered targets without advancing")
    decision_actions.add_argument("--pause", action="store_true", help="pause the validated run")
    decision_actions.add_argument("--resume", action="store_true", help="resume a paused run")
    decision_run.add_argument("--cursor", help="register or replay the page at this decimal ordinal")
    decision_run.add_argument("--budget", help="fixed maximum number of distinct targets started")
    decision_run.add_argument("--compare-current", action="store_true", help="with --inspect, compare the frozen run with the current plan")
    decision_run.add_argument("--start", default="0", help="decimal ordinal for inspection")
    skeletons = commands.add_parser("combination-explore", help="page manual operation skeletons from a candidate catalog")
    skeletons.add_argument("--input", required=True, help="project-relative JSON catalog bundle")
    skeletons.add_argument("--kind", required=True, choices=["simultaneous_pair", "ordered_pair", "simultaneous_triple"])
    selection = skeletons.add_mutually_exclusive_group(required=True)
    selection.add_argument("--operation", action="append", help="operation ID; repeat to select more")
    selection.add_argument("--all-operations", action="store_true")
    continuation = skeletons.add_mutually_exclusive_group()
    continuation.add_argument("--cursor", help="JSON cursor returned by the preceding page")
    continuation.add_argument("--run-id", help="create or resume a local durable enumeration")
    skeletons.add_argument("--inspect", action="store_true", help="read registered targets for --run-id without advancing")
    skeletons.add_argument("--start", help="decimal ordinal for --inspect")
    skeletons.add_argument("--compare-current", action="store_true", help="with --inspect, compare frozen and current inputs")
    skeletons.add_argument("--size", type=int, default=100)
    skeletons.add_argument("--max-cases", help="decimal run budget (maxCases) fixed at creation; not the denominator")
    skeletons.add_argument("--work", choices=["acquire", "commit", "finalize", "retry", "pause", "resume", "recover", "approve", "cancel"],
                           help="work step on --run-id (needs --request-id)")
    skeletons.add_argument("--request-id", help="idempotency ID for --work; resend it after a lost response")
    skeletons.add_argument("--at-ordinal", help="expected enumeration cursor; retry the same ordinal and size after a lost response")
    skeletons.add_argument("--token", help="lease token for acquire/commit (unique per attempt)")
    skeletons.add_argument("--lease-seconds", type=int, default=300)
    skeletons.add_argument("--target-key", help="target for commit")
    skeletons.add_argument("--result", choices=["proposed", "needs_review", "blocked", "failed"], help="commit result")
    skeletons.add_argument("--work-output", help="JSON text recorded with the commit")
    skeletons.add_argument("--budget-stopped", action="store_true", help="finalize: the run stopped on its budget")
    high = commands.add_parser("high-order-plan", help="read-only M3 high-order/resource/domain skeleton plan")
    high.add_argument("--input", required=True, help="project-relative candidate catalog bundle")
    high.add_argument("--operation", action="append", required=True, help="catalog operation ID; repeat")
    high.add_argument("--kind", choices=["simultaneous_k", "ordered_k"], required=True)
    high.add_argument("--arity", type=int, required=True)
    high.add_argument("--max-arity", type=int, required=True)
    high.add_argument("--domain", action="append", required=True, help="clock domain per occurrence")
    high.add_argument("--resources", help="JSON object mapping occurrence IDs to finite resource values")
    high.add_argument("--resource-ordinal", help="inspect one resource assignment by zero-based decimal ordinal")
    high.add_argument("--time-points", help="JSON pair of domain/edge points to compare")
    high.add_argument("--register", action="store_true", help="register a page in the local M3 ledger")
    high.add_argument("--expected-next", type=int, default=0, help="expected registration cursor")
    high.add_argument("--budget", type=int, help="cumulative registration budget")
    high.add_argument("--registered-start", type=int, help="read registered skeletons from this ordinal")
    history = commands.add_parser("operation-history", help="read-only display of an operation history JSON Lines file")
    history.add_argument("--input", required=True, help="project-relative JSON Lines history file")
    export = commands.add_parser("export-review", help="write a scoped review pack to a new file")
    export.add_argument("--requirement", action="append", required=True)
    export.add_argument("--kind", choices=["json", "csv", "markdown", "html"], required=True)
    export.add_argument("--output", type=Path, required=True)
    export.add_argument("--run")
    gap_approve = commands.add_parser("gap-approve-record", help="Apply a registered canonical GapAction to the local journal")
    gap_approve.add_argument("action_id")
    gap_approve.add_argument("--actor", required=True)
    gap_approve.add_argument("--expected-digest", required=True)
    gap_approve.add_argument("--expected-snapshot", required=True,
                             help="Snapshot ID inspected by the reviewer")
    gap_approve.add_argument("--ack-limited", action="store_true")
    gap_approve.add_argument("--apply", action="store_true", help="Confirm local journal write")

    evidence = commands.add_parser("evidence").add_subparsers(dest="action", required=True)
    evidence.add_parser("inputs", help="show reproducible model input digests")
    normalize = evidence.add_parser("normalize", help="preview captured UVM, coverage and formal reports")
    normalize.add_argument("report", help="project-relative JSON report file")
    normalize.add_argument("--output", type=Path, help="project-relative file to write the normalization record to")
    manifest = evidence.add_parser("import")
    manifest.add_argument("manifest", type=Path)
    manifest.add_argument("--dry-run", action="store_true")
    manifest.add_argument("--command-artifact", help="Registered log artifact containing the JSON command list")
    fifo = evidence.add_parser("fifo-manifest", help="write an EvidenceRun manifest for the async FIFO inspection receipt")
    fifo.add_argument("--artifact", required=True, help="Registered log artifact holding the exact receipt bytes")
    fifo.add_argument("--run", required=True)
    fifo.add_argument("--started-at", required=True)
    fifo.add_argument("--ended-at", required=True)
    fifo.add_argument("--output", type=Path, required=True)
    noc = evidence.add_parser("noc-manifest", help="write an EvidenceRun manifest for the NoC structural inspection receipt")
    noc.add_argument("--artifact", required=True, help="Registered log artifact holding the exact receipt bytes")
    noc.add_argument("--run", required=True)
    noc.add_argument("--started-at", required=True)
    noc.add_argument("--ended-at", required=True)
    noc.add_argument("--output", type=Path, required=True)
    for name, label in (("axi-manifest", "AXI arbiter"), ("mshr-manifest", "L2 MSHR")):
        command = evidence.add_parser(name, help=f"write a versioned {label} source inspection manifest")
        command.add_argument("--artifact", required=True, help="Registered log containing the exact receipt bytes")
        command.add_argument("--run", required=True)
        command.add_argument("--started-at", required=True)
        command.add_argument("--ended-at", required=True)
        command.add_argument("--output", type=Path, required=True)
    serve = commands.add_parser("serve")
    serve.add_argument("--host", choices=["127.0.0.1"], default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--no-open", action="store_true", help="do not open the workbench in a browser")
    serve.add_argument("--provider-config", type=Path, help="JSON provider declarations; credentials come from environment variables")
    serve.add_argument("--allow-external-send", action="store_true", help="allow eligible tasks to send bounded context to remote providers")
    serve.add_argument("--project-to-open", type=Path, action="append", default=[],
                       help="register an additional project root for the project picker; repeat as needed")
    return parser.parse_args(argv)


def project_dir(path):
    if path:
        root = path.parent if path.name == "sael.project.yaml" else path
        choices = [root]
    else:
        cwd = Path.cwd()
        choices = [cwd, *cwd.parents]
    for root in choices:
        if (root / "sael.project.yaml").is_file():
            return root.resolve()
    raise ValueError("sael.project.yaml not found")


def location(value):
    # The final one or two numbers are coordinates; retain the drive colon.
    match = re.fullmatch(r"(.+?):([0-9]+)(?::([0-9]+))?", value)
    if not match:
        raise ValueError("expected PATH:LINE[:COLUMN]")
    return match[1], int(match[2]), int(match[3]) if match[3] else None


CHECK_ENGINE = dict(id="sael-check", version="1", determinismClass="pure_deterministic")


def repeatability_report(first, second):
    """Compare the complete canonical check projection, including diagnostics."""
    import sael.source.model_loader as loader
    first_digest, second_digest = loader.digest(first), loader.digest(second)
    return dict(matched=first_digest == second_digest, firstDigest=first_digest,
                rebuildDigest=second_digest)


def report(m, rules=None):
    import sael.source.model_loader as loader
    ds = sorted(m.diagnostics, key=loader.diagnostic_sort_key)
    if rules:
        allowed = {"SCH-001", "ID-001", "REF-001", "TRC-001", "TRC-002", "ANC-001", "ANC-002", "ANC-003",
                   "REV-001", "REV-002", "VP-001", "VP-002", "COV-001", "EV-001", "EV-002", "EV-003",
                   "HIER-001", "SEC-001"}
        if set(rules) - allowed:
            raise ValueError("unknown rule ID")
        ds = [d for d in ds if d["ruleId"] in rules or d["ruleId"] in {"SEC-001", "SCH-001"}]
    summary = dict(blocking=sum(d["blocking"] for d in ds),
                   errors=sum(d["severity"] == "error" for d in ds),
                   warnings=sum(d["severity"] == "warning" for d in ds),
                   waived=sum("waiverId" in d for d in ds))
    return dict(schemaVersion=1, profileId=m.profile, snapshotId=m.snapshot_id,
                complete=m.complete, diagnostics=ds, summary=summary, checkEngine=dict(CHECK_ENGINE))


def at_source(m, path, line, column=None):
    target = Path(path.replace("\\", "/"))
    if not target.is_absolute():
        target = m.root / target
    ids = [aid for aid, p in m.paths.items() if p == target]
    if len(ids) != 1:
        raise ValueError("source path is unregistered, ambiguous or unavailable in this profile")
    aid = ids[0]
    if line is not None:
        text = m.sources[aid].read(line, 1)[0]
        if column is not None and not 1 <= column <= len(text) + 1:
            raise ValueError("column out of range")
    found, missing = set(), set()
    for r in m.by_kind["Anchor"]:
        if r["artifact"] != aid:
            continue
        if r["id"] not in m.resolved:
            missing.add(r["id"])
            continue
        sp = m.anchor_spans[r["id"]]
        start = sp["startLine"], sp["startColumn"]
        end = sp["endLine"], sp["endColumn"]
        if line is None or (column is None and start < (line+1, 1) and end > (line, 1)) or (
                column is not None and start <= (line, column) < end):
            found.add(r["id"])
    entities = {r["id"] for r in m.records.values() if found.intersection(r.get("sourceAnchors", []))}
    matches = []
    for r in m.by_kind["Trace"]:
        if m.profile not in r["scope"]:
            continue
        if found.intersection(a["anchorId"] for a in r["anchors"]):
            matches.append(r["id"])
            entities.add(r["from"]["id"])
    return dict(artifactId=aid, entityIds=sorted(entities), traceIds=sorted(matches),
                anchorIds=sorted(found), unresolvedAnchorIds=sorted(missing),
                status="matched" if found else "unresolved" if missing else "empty")


def contract(m, selection):
    ids = set(selection["entityIds"])
    requirements = {k for k in ids if m.records.get(k, {}).get("kind") == "Requirement"}
    patterns = {k for k in ids if m.records.get(k, {}).get("kind") == "VerificationPattern"}
    for pid in patterns:
        requirements.update(m.records[pid]["requirements"])
    # A pattern can declare its requirement before a verified_by trace exists.
    # Keep it discoverable in this contract view without implying trace approval.
    for pattern in m.by_kind["VerificationPattern"]:
        if (m.profile in pattern.get("profiles", [m.profile])
                and requirements.intersection(pattern["requirements"])):
            patterns.add(pattern["id"])
    pattern_traces = {}
    for t in m.by_kind["Trace"]:
        if m.profile in t["scope"] and t["relation"] == "verified_by" and t["from"]["id"] in requirements:
            pid = t["to"]["id"]
            patterns.add(pid)
            pattern_traces.setdefault(pid, []).append(t)
    selection["requirements"] = [m.records[k] for k in sorted(requirements) if k in m.records]
    selection["patterns"] = [m.records[k] for k in sorted(patterns)
                             if m.records.get(k, {}).get("kind") == "VerificationPattern"]
    selection["patternRelations"] = [
        dict(patternId=p["id"], declaredRequirementIds=sorted(requirements.intersection(p["requirements"])),
             traces=[dict(id=t["id"], requirementId=t["from"]["id"],
                          resolved=t["id"] in m.valid_traces,
                          reviewState=m.reviews.get(t["id"], {}).get("decision", "proposed"))
                     for t in sorted(pattern_traces.get(p["id"], []), key=lambda t: t["id"])])
        for p in selection["patterns"]]
    selection["constraintCandidates"] = [
        dict(requirementId=r["id"], acceptance=ac) for r in selection["requirements"]
        for ac in r.get("acceptance", [])
    ]
    return selection


def inspect(m, entity, field, depth, limit):
    import sael.source.model_loader as loader
    from sael.server.api_read import View
    if not (0 <= depth <= 32 and 1 <= limit <= 500):
        raise ValueError("expected depth 0..32, limit 1..500")
    view = View(m)
    try:
        record = view.records.get(entity)
        if not record or (field and field not in loader.fields(record)):
            raise ValueError("unknown entity or field")
        queue = deque([(entity, field, [])])
        seen, links, truncated = set(), [], False
        while queue:
            rid, slot, path = queue.popleft()
            if len(path) == depth:
                continue
            for side, index in (("from", view.outgoing), ("to", view.incoming)):
                for t in index.get(rid, []):
                    if t["id"] in seen or (slot and t[side].get("fieldId") != slot):
                        continue
                    if len(links) == limit:
                        truncated = True
                        break
                    seen.add(t["id"])
                    link = view._link(t, side == "to", path)
                    links.append(link)
                    if not link.get("targetArtifactId"):
                        queue.append((link["targetId"], link.get("targetFieldId"), link["path"]))
                if truncated:
                    break
            if truncated:
                break
        status = "empty" if not links else "matched"
        if any(link["resolutionState"] != "resolved" for link in links):
            status = "unresolved"
        result = dict(record=record, fieldId=field, links=links, status=status,
                      truncated=truncated)
        typed_component = m.typed_components.get(entity)
        if typed_component is not None:
            result["typedComponent"] = typed_component
        return result
    finally:
        view.db.close()


def execute(args):
    if args.command == "doctor":
        from sael.cli.runtime_diagnostics import diagnose
        result = diagnose()
        return result, 0 if result["available"] else 1
    if args.command == "index" and args.dry_run and (args.combination_db or args.snapshot_db):
        raise ValueError("--dry-run cannot write an index")
    if args.command == "init":
        from sael.project.project_init import initialize
        return initialize(args), 0
    if args.command == "eval-condition":
        import sael.core.expr_eval as expr_eval
        bindings = {}
        for item in args.bind:
            name, separator, literal = item.partition("=")
            if not separator or not name.strip():
                raise ValueError("--bind expects NAME=LITERAL")
            if name.strip() in bindings:
                raise ValueError(f"duplicate binding: {name.strip()}")
            bindings[name.strip()] = expr_eval.binding_from_text(literal.strip())
        result = expr_eval.evaluate_condition(args.condition, bindings)
        return result, 0 if result["status"] == "value" else 3        # only a defined value is a success
    if args.command == "eval-typed-expression":
        from sael.core.typed_expression_evaluation import evaluate
        def read_json(path):
            with path.open("rb") as stream:
                data = stream.read(8 * 1024 * 1024 + 1)
            if len(data) > 8 * 1024 * 1024:
                raise ValueError("typed expression input exceeds 8 MiB")
            return json.loads(data.decode("utf-8"))
        result = evaluate(read_json(args.expression), read_json(args.context),
                          snapshot_id=args.snapshot_id, profile_id=args.profile_id,
                          types=read_json(args.types) if args.types else None,
                          function_versions=read_json(args.function_versions) if args.function_versions else None)
        return result, 0 if result["status"] == "value" else 3
    if args.command == "solver-task":
        import sael.analysis.solver_task_adapter as solver_task_adapter
        task = json.loads(args.task.read_text(encoding="utf8"))
        if not isinstance(task, dict):
            raise ValueError("solver task must be a JSON object")
        result = solver_task_adapter.execute(task)
        return result, 0 if result["status"] in ("sat", "unsat") else 3
    project = project_dir(args.project)
    if args.command == "snapshot-recover":
        from sael.server.snapshot_index import IndexBuildError, recover_interrupted
        from sael.source.model_loader import safe_path
        try:
            return recover_interrupted(safe_path(project, args.index), apply=args.apply,
                                       workbench_stopped=args.workbench_stopped), 0
        except IndexBuildError as exc:
            raise ValueError(str(exc)) from exc
    if args.command == "gate-check":
        import sael.core.ai_change_gate as ai_change_gate
        result = ai_change_gate.gate_candidate(project, json.loads(args.manifest.read_text(encoding="utf8")))
        return result, 0 if result["status"] == "needs_review" else 1
    if args.command == "cache-recover":
        from sael.source.source_index import recover_offset_index
        return recover_offset_index(project, args.apply), 0
    if args.command == "serve":
        if not 0 <= args.port <= 65535:
            raise ValueError("invalid port")
        from sael.cli.runtime_diagnostics import diagnose
        runtime = diagnose(check_imports=False)
        missing = [d["distribution"] for d in runtime["dependencies"] if d["state"] == "unavailable"]
        if missing:
            print("Unavailable dependencies: " + ", ".join(missing) + ". Run sael doctor for details.", file=sys.stderr)
        from sael.server import app as serve
        try:
            serve.run(project, args.port, args.profile, provider_config=args.provider_config,
                      external_send_enabled=args.allow_external_send, open_browser=not args.no_open,
                      project_roots=args.project_to_open)
        except OSError as exc:
            if exc.errno == errno.EADDRINUSE or getattr(exc, "winerror", None) == 10048:
                raise ValueError(f"Port {args.port} is already in use. Choose another --port or --port 0.") from exc
            raise
        return {}, 0
    import sael.source.model_loader as loader
    dry = args.command == "index" and args.dry_run
    m = loader.load(project, args.profile, getattr(args, "strict", False), dry_run=dry,
                    full=getattr(args, "full", False) or
                         (args.command == "index" and bool(args.snapshot_db)),
                    baseline=getattr(args, "baseline", None), verify=True)
    if dry:
        return dict(dryRun=True, profileId=m.profile, records=len(m.records), full=args.full,
                    inputs=sorted(m.paths), diagnostics=m.diagnostics), 2 if m.fatal else 0
    if args.command == "gap-approve-record":
        from sael.review.gap_approval import approve_registered
        from sael.project.project_write_lock import publication_lock
        from dataclasses import asdict
        with publication_lock(m.root):
            m = loader.load(project, args.profile, previous=m, verify=True)
            if not args.apply:
                raise ValueError("A registered GapAction and --apply are required")
            path = loader.safe_path(m.root, ".sael-workbench/canonical-gap-actions.sqlite")
            state, applied = approve_registered(m, args.action_id, args.expected_digest,
                args.expected_snapshot, args.actor, args.ack_limited)
        return dict(state=asdict(state), applied=applied, journal=str(path)), 0
    result = report(m, getattr(args, "rule", None))
    if args.command == "check" and args.verify_repeatability:
        rebuilt = loader.load(project, args.profile, args.strict, full=True,
                              baseline=args.baseline, verify=True)
        # Rule selection controls presentation. CI repeatability must cover
        # the entire diagnostic set, including rules omitted from the view.
        comparison = repeatability_report(report(m), report(rebuilt))
        result["repeatability"] = comparison
        if not comparison["matched"] or rebuilt.fatal:
            return result, 2
    if m.fatal:
        return result, 2
    if args.command == 'diagram-targets':
        from sael.source.diagram import targets_for_anchors
        data = targets_for_anchors(m, args.diagram, args.anchors)
        return data, 0 if data['status'] == 'resolved' else 1
    if args.command == 'spec-authoring-inventory':
        from sael.ai.authoring_inventory import project_inventory, inventory_page
        manifest = project_inventory(m, args.artifact)
        return inventory_page(manifest, args.offset, args.limit), 0
    if args.command == 'pattern-reduction':
        from sael.verification.pattern_reduction_run import evaluate
        from sael.source.preview_file import read_preview
        raw, input_digest = read_preview(loader.safe_path(m.root, args.input))
        job = json.loads(raw)
        if not isinstance(job, dict) or (job.get('snapshotId'), job.get('profileId')) != (m.snapshot_id, m.profile):
            raise ValueError('reduction job must match the current snapshot and profile')
        result = evaluate(job)
        return dict(data=result, inputFileDigest=input_digest), 0 if result['status'] == 'ok' else 1
    if args.command == 'csr-interrupt-trace':
        import sael.core.csr_interrupt_trace as csr_interrupt_trace
        path = loader.safe_path(m.root, args.candidate)
        with path.open('rb') as stream:
            raw = stream.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise ValueError('CSR candidate exceeds 1 MiB')
        candidate = json.loads(raw.decode('utf-8-sig'))
        if not isinstance(candidate, dict) or not isinstance(candidate.get('fields'), list) or not isinstance(candidate.get('steps'), list):
            raise ValueError('CSR candidate fields and steps are required')
        return csr_interrupt_trace.report(m, candidate), 0
    if args.command == 'reference-scoreboard':
        import sael.verification.reference_scoreboard as reference_scoreboard
        path = loader.safe_path(m.root, args.candidate)
        with path.open('rb') as stream:
            raw = stream.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise ValueError('reference scoreboard candidate exceeds 1 MiB')
        candidate = json.loads(raw.decode('utf-8-sig'))
        if not isinstance(candidate, dict) or not isinstance(candidate.get('model'), dict):
            raise ValueError('model object is required')
        return reference_scoreboard.view(candidate['model'], candidate.get('rtlDigests', []),
                                         candidate.get('evidence', []), candidate.get('runner'),
                                         m.snapshot_id, m.profile), 0
    if args.command == "release-assess":
        import sael.core.product_release_workflow as product_release_workflow
        assessment = product_release_workflow.assess(m, args.manifest, args.reviews, args.history, args.record)
        return assessment, 0 if assessment["decision"]["decision"] == "ready_for_review" else 1
    if args.command == "import-spec":
        import sael.source.spec_import as spec_import
        data = (spec_import.apply(m, args.file, m.snapshot_id, args.apply) if args.apply
                else spec_import.plan(m, args.file, collect_records=False)[0])
        return data, 1 if data["problems"] else 0
    if args.command == "high-order-plan":
        from sael.core.combination_catalog import CombinationCatalog
        from sael.analysis.high_order_exploration import build_record
        from sael.source.preview_file import read_preview
        from sael.combination.integer_partitions import digest
        raw, input_digest = read_preview(loader.safe_path(m.root, args.input))
        bundle = json.loads(raw)
        if not isinstance(bundle, dict) or not isinstance(bundle.get('catalog'), list):
            raise ValueError('Expected a catalog array')
        catalog = CombinationCatalog(m, bundle['catalog'])
        if not all(catalog.get(key, 'OperationDefinition') for key in args.operation):
            raise ValueError('Unknown or invalid operation')
        if not all(catalog.get(key, 'DomainDefinition') for key in args.domain):
            raise ValueError('Unknown or invalid clock domain')
        minimum = 3 if args.kind == 'ordered_k' else 4
        if not minimum <= args.arity <= args.max_arity <= 256 or len(args.domain) != args.arity:
            raise ValueError('M3 requires ordered triples or arity >= 4, within max-arity <= 256, and one domain per occurrence')
        resources = json.loads(args.resources) if args.resources else None
        if resources is not None and (not isinstance(resources, dict) or not resources or any(
                not isinstance(k, str) or not isinstance(v, list) or not all(type(x) in (str, int) for x in v)
                for k, v in resources.items())):
            raise ValueError('Invalid resource axes')
        plan = build_record(m.snapshot_id, args.operation, args.kind, args.arity, args.max_arity,
                            resources, args.domain, approved_schedule=False)
        registration_plan = plan
        plan = dict(plan)
        registration = None
        if args.register:
            if args.budget is None:
                raise ValueError('--register requires --budget')
        elif args.budget is not None or args.expected_next != 0:
            raise ValueError('--budget and --expected-next require --register')
        if args.resource_ordinal is not None:
            from sael.analysis.high_order_exploration import resource_case_at
            if not resources or not args.resource_ordinal.isascii() or not args.resource_ordinal.isdecimal() or len(args.resource_ordinal) > 256:
                raise ValueError('Resource ordinal requires finite resource axes and a decimal index')
            plan['resourceCase'] = resource_case_at(resources, int(args.resource_ordinal))
        if args.time_points is not None:
            from sael.analysis.high_order_exploration import temporal_relation
            points = json.loads(args.time_points)
            if (not isinstance(points, list) or len(points) != 2 or any(
                    not isinstance(p, dict) or p.get('domain') not in args.domain for p in points)):
                raise ValueError('Time points must use declared occurrence domains')
            plan['timeRelation'] = temporal_relation(*points)
        plan['profileId'] = m.profile
        plan['catalogDigest'] = input_digest
        digest_inputs = [plan['inputDigest'], m.profile, input_digest]
        if args.resource_ordinal is not None:
            digest_inputs.append(args.resource_ordinal)
        if args.time_points is not None:
            digest_inputs.append(args.time_points)
        plan['planDigest'] = digest(digest_inputs)
        plan['entryPoint'] = 'high-order-plan'
        if args.register:
            from sael.analysis.high_order_frontier import advance
            registration = advance(m, registration_plan, expected_next=args.expected_next, budget=args.budget,
                                   catalog_digest=input_digest)
        if args.registered_start is not None:
            from sael.analysis.high_order_frontier import page
            if args.register:
                raise ValueError('Read and registration must be separate requests')
            registration = page(m, registration_plan, start=args.registered_start, catalog_digest=input_digest)
        result = dict(data=plan, inputDigest=input_digest)
        if registration is not None:
            result['registration'] = registration
        return result, 0
    if args.command == "decision-enumerate":
        from contextlib import closing
        from sael.combination.decision_enumeration import compare_run, inspect_run, register_page, control_run
        from sael.core import exploration_queue as queue
        if not args.inspect and args.start != "0":
            raise ValueError("--start requires --inspect")
        if args.compare_current and not args.inspect:
            raise ValueError("--compare-current requires --inspect")
        if (args.inspect or args.pause or args.resume) and (args.cursor is not None or args.budget is not None):
            raise ValueError("--cursor and --budget require registration")
        name = ".sael-workbench/decision-enumeration.sqlite"
        for suffix in ("", "-journal", "-wal", "-shm"):
            loader.safe_path(m.root, name + suffix)
        path = loader.safe_path(m.root, name)
        try:
            if args.inspect:
                if not path.is_file():
                    raise ValueError("No local decision enumeration queue")
                with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
                    conn.row_factory = sqlite3.Row
                    conn.execute("BEGIN")
                    read = compare_run if args.compare_current else inspect_run
                    data = read(m, conn, args.run_id, args.table, args.start, args.size)
            else:
                path.parent.mkdir(exist_ok=True)
                loader.safe_path(m.root, name)
                with closing(queue.open_queue(path)) as conn:
                    if args.pause or args.resume:
                        data = control_run(m, conn, args.run_id, args.table, "pause" if args.pause else "resume")
                    else:
                        data = register_page(m, conn, args.run_id, args.table, args.size,
                                             at_ordinal=args.cursor, budget=args.budget)
        except queue.QueueError as exc:
            raise ValueError(str(exc)) from exc
        return dict(data=data), 0
    if args.command == "operation-history":
        from sael.analysis import operation_history
        history = operation_history.load(loader.safe_path(m.root, args.input))
        chain = operation_history.verify_chain(history['events'])
        data = {'rows': operation_history.render(history['events']).splitlines(),
                'diagnostics': history['diagnostics'], 'chain': chain}
        return data, 0 if chain['ok'] and not history['diagnostics'] else 1
    if args.command == "combination-explore":
        from sael.core.combination_catalog import CombinationCatalog
        from sael.combination.combination_skeletons import explore
        from sael.source.preview_file import read_preview
        raw, input_digest = read_preview(loader.safe_path(m.root, args.input))
        bundle = json.loads(raw)
        if not isinstance(bundle, dict) or not isinstance(bundle.get("catalog"), list):
            raise ValueError("Expected a catalog array")
        entries = bundle["catalog"]
        if args.all_operations:
            catalog = CombinationCatalog(m, entries)
            operations = [key for key in catalog.records if catalog.get(key, "OperationDefinition")]
        else:
            operations = args.operation
        if args.inspect and not args.run_id or args.start is not None and not args.inspect:
            raise ValueError("--inspect requires --run-id; --start requires --inspect")
        if args.compare_current and not args.inspect:
            raise ValueError("--compare-current requires --inspect")
        if args.work and (args.run_id is None or args.inspect or not args.request_id):
            raise ValueError("--work requires --run-id and --request-id and not --inspect")
        if args.at_ordinal is not None and (not args.run_id or args.inspect or args.work):
            raise ValueError("--at-ordinal requires --run-id and cannot be used with --inspect or --work")
        if args.max_cases is not None and (not args.run_id or args.inspect or args.work):
            raise ValueError("--max-cases requires --run-id and cannot be used with --inspect or --work")
        if args.run_id is not None:
            from contextlib import closing
            from sael.combination.combination_skeletons import compare_run, inspect_run, register_page, work_run
            import sael.core.exploration_queue as queue
            suffixes = ("", "-journal", "-wal", "-shm")
            for suffix in suffixes:
                loader.safe_path(m.root, ".sael-workbench/operation-exploration.sqlite" + suffix)
            path = loader.safe_path(m.root, ".sael-workbench/operation-exploration.sqlite")
            try:
                if args.inspect:
                    if not path.is_file():
                        raise ValueError("No local operation queue")
                    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
                        conn.row_factory = sqlite3.Row
                        conn.execute("BEGIN")
                        read = compare_run if args.compare_current else inspect_run
                        data = read(m, entries, args.kind, operations, conn, args.run_id,
                                    args.start if args.start is not None else "0", args.size)
                elif args.work:
                    if not path.is_file():
                        raise ValueError("No local operation queue")
                    if args.work == "acquire":
                        params = dict(token=args.token, leaseSeconds=args.lease_seconds)
                    elif args.work == "commit":
                        params = dict(targetKey=args.target_key, token=args.token, status=args.result, output=args.work_output)
                    elif args.work in ("retry", "approve", "cancel"):
                        params = dict(targetKey=args.target_key)
                    elif args.work == "recover":
                        params = {}
                    else:
                        params = dict(budgetStopped=args.budget_stopped)
                    with closing(queue.open_queue(path)) as conn:
                        data = work_run(m, entries, args.kind, operations, conn, args.run_id, args.request_id, args.work, params)
                else:
                    path.parent.mkdir(exist_ok=True)
                    loader.safe_path(m.root, ".sael-workbench/operation-exploration.sqlite")
                    with closing(queue.open_queue(path)) as conn:
                        data = register_page(m, entries, args.kind, operations, conn, args.run_id, args.size,
                                             at_ordinal=args.at_ordinal, budget=args.max_cases)
            except queue.QueueError as exc:
                raise ValueError(str(exc)) from exc
        else:
            cursor = json.loads(args.cursor) if args.cursor else None
            data = explore(m, entries, args.kind, operations, cursor, args.size)
        result["data"] = dict(data, inputDigest=input_digest)
        return result, 0
    if args.command == 'fifo-pair-preview':
        from sael.source.preview_file import read_preview
        from sael.combination.interaction_cases import evaluate_sync_fifo_pair
        raw, input_digest = read_preview(loader.safe_path(m.root, args.input))
        data = json.loads(raw)
        fields = {'case', 'operations', 'operationKinds', 'initialOccupancies', 'depth'}
        if not isinstance(data, dict) or set(data) != fields:
            raise ValueError('FIFO pair input requires case, operations, operationKinds, initialOccupancies and depth')
        candidate = evaluate_sync_fifo_pair(data['case'], data['operations'], operation_kinds=data['operationKinds'],
                                            initial_occupancies=data['initialOccupancies'], depth=data['depth'])
        return dict(candidateOnly=True, inputDigest=input_digest, data=candidate), 0 if candidate['status'] == 'candidate' else 1
    if args.command == "combination-check":
        from sael.core.combination_catalog import check_bundle
        from sael.source.preview_file import read_preview
        from sael.core.decision_catalog import candidate_page
        import re
        raw, digest = read_preview(loader.safe_path(m.root, args.input))
        bundle = json.loads(raw)
        data = check_bundle(m, bundle)
        if args.table_page:
            start = args.start if args.start is not None else "0"
            size = args.size if args.size is not None else 25
            if not re.fullmatch(r"0|[1-9][0-9]{0,127}", start) or not 1 <= size <= 100:
                raise ValueError("Invalid table page")
            table = next((t for t in bundle.get("tables", []) if t["id"] == args.table_page), None)
            result_table = next((t for t in data.get("tables", []) if t["id"] == args.table_page), None)
            if not table or not result_table or result_table["issues"]:
                raise ValueError("Table candidate unavailable or invalid")
            data["tablePage"] = candidate_page(table, int(start), size)
        elif args.start is not None or args.size is not None:
            raise ValueError("--start and --size require --table-page")
        data["inputDigest"] = digest
        result["data"] = data
        invalid = (data["catalogErrors"] or any(c["issues"] for c in data["cases"])
                   or any(t["issues"] for t in data.get("tables", [])))
        return result, 1 if invalid or data["duplicateCandidates"] else 0
    if args.command == "index":
        result.update(records=len(m.records), files=len(m.sources), anchors=len(m.resolved),
                      links=len(m.valid_traces))
        if args.snapshot_db:
            from sael.source.snapshot_projection import build
            result["snapshotIndex"] = build(m, args.snapshot_db)
        if args.combination_db:
            from sael.combination.combination_index_cli import build
            result["derivedIndex"] = build(m, args.combination_db)
    elif args.command == "check":
        # Rule selection filters presentation only; CI must still see all blockers.
        return result, int(any(d["blocking"] for d in m.diagnostics) or (args.strict and not m.complete))
    elif args.command == "inspect":
        result["data"] = inspect(m, args.entity, args.field, args.depth, args.limit)
    elif args.command == "trace":
        result["data"] = at_source(m, *location(args.location))
    elif args.command == "relocate-anchor":
        from sael.core.resolver import relocate_from_baseline
        from sael.source.source_index import open_source
        anchor = m.records.get(args.anchor)
        if not anchor or anchor["kind"] != "Anchor" or anchor["artifact"] not in m.sources:
            raise ValueError("Unknown anchor or source")
        data = relocate_from_baseline(m.sources[anchor["artifact"]], anchor, open_source(args.baseline_source))
        result["data"] = dict(anchorId=args.anchor, artifactId=anchor["artifact"], **data)
        return result, 0 if data["status"] == "candidate" else 1
    elif args.command == "relocate-anchors":
        from sael.core.resolver import relocate_batch_from_baseline
        from sael.source.source_index import open_source
        if args.artifact not in m.sources:
            raise ValueError("Unknown artifact source")
        anchors = []
        for key in args.anchors:
            anchor = m.records.get(key)
            if not anchor or anchor["kind"] != "Anchor" or anchor["artifact"] != args.artifact:
                raise ValueError("Unknown anchor or artifact mismatch")
            anchors.append((key, anchor))
        data = relocate_batch_from_baseline(m.sources[args.artifact], anchors, open_source(args.baseline_source))
        result["data"] = dict(artifactId=args.artifact, anchors=data)
        return result, 0 if all(item["status"] == "candidate" for item in data.values()) else 1
    elif args.command == "refresh-artifact":
        import sael.source.artifact_refresh as artifact_refresh
        result["data"] = (artifact_refresh.apply(m, args.artifact, args.reason, args.apply)
                          if args.apply else artifact_refresh.plan(m, args.artifact, args.reason)[0])
    elif args.command == "contract":
        result["data"] = contract(m, at_source(m, args.path, args.line))
    elif args.command == "coverage":
        from sael.verification.coverage_report import report as coverage_report
        result["data"] = coverage_report(m, args.by, args.run)
    elif args.command == 'gap-draft-work':
        from sael.analysis.gap_drafts import draft_work_page
        result['data'] = draft_work_page(m, args.case_id, args.expectation_id, args.draft_id,
                                         args.revision, args.offset)
    elif args.command == "export-review":
        import sael.review.review_export as review_export
        sidecar = loader.safe_path(m.root, m.config["roots"]["sidecar"])
        if args.output.resolve().is_relative_to(sidecar):
            raise ValueError("Review exports must be outside the sidecar")
        data = review_export.pack(m, args.requirement, args.run)
        review_export.write(args.output, data, args.kind)
        return dict(output=str(args.output), snapshotId=m.snapshot_id, requirements=len(data["requirements"])), 0
    elif args.command == "evidence":
        import sael.verification.evidence as evidence
        if args.action == "inputs":
            return dict(inputs=evidence.input_digests(m), requiredFromRunner=["commandDigest"]), 0
        if args.action == "normalize":
            from sael.verification.evidence_adapters import register_reports
            path = loader.safe_path(m.root, args.report)
            with path.open("rb") as stream:
                raw = stream.read(8 * 1024 * 1024 + 1)
            if len(raw) > 8 * 1024 * 1024:
                raise ValueError("Report exceeds the 8 MiB preview limit")
            reports = json.loads(raw.decode("utf-8-sig"))
            if isinstance(reports, dict):
                reports = [reports]
            if not isinstance(reports, list) or len(reports) > 100:
                raise ValueError("Expected at most 100 report objects")
            evidence.evaluate(m)
            runs = {}
            for run in m.by_kind["EvidenceRun"]:
                hashes = {aid: m.sources[aid].hash for aid in run["artifacts"] if aid in m.sources}
                runs.setdefault(run["runId"], []).append(dict(state=m.runs.get(run["id"], "unknown"),
                    profileId=run["profileId"], tool=run["tool"], provenance=run["provenance"],
                    artifactHashes=hashes))
            result = register_reports(reports, m.snapshot_id, m.profile, runs=runs)
            result["reproduceCommand"] = f"sael --project {m.root} evidence normalize {args.report}"
            if args.output:
                output = loader.safe_path(m.root, str(args.output))
                if output == path:
                    raise ValueError("Record output must not overwrite the input report")
                result["record"] = str(args.output)
                result["reproduceCommand"] += f" --output {args.output}"
                output.write_text(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf8")
            return result, 0
        if args.action in {"fifo-manifest", "noc-manifest", "axi-manifest", "mshr-manifest"}:
            if args.action == "fifo-manifest":
                from sael.verification.async_fifo_workbench import evidence_manifest, inspect_fifo as inspect_ip
            elif args.action == "noc-manifest":
                from sael.verification.noc_credit_workbench import evidence_manifest, inspect_noc as inspect_ip
            elif args.action == "axi-manifest":
                from sael.verification.axi_arbiter_workbench import evidence_manifest, inspect_arbiter as inspect_ip
            else:
                from sael.verification.mshr_workbench import evidence_manifest, inspect_mshr as inspect_ip
            receipt = inspect_ip(m)
            run = evidence_manifest(m, receipt, args.artifact, args.run, args.started_at, args.ended_at)
            args.output.write_text(json.dumps(run, ensure_ascii=False, sort_keys=True), encoding="utf8")
            return dict(output=str(args.output), runId=args.run,
                        results=[(r["patternId"], r["status"]) for r in run["results"]]), 0
        return evidence.import_manifest_serialized(m, args.manifest, args.dry_run, command_artifact=args.command_artifact), 0
    return result, 0


def main(argv=None):
    args = parse(argv)
    try:
        result, code = execute(args)
    except KeyboardInterrupt:
        return 130
    except (ValueError, OSError, TypeError, RecursionError, ImportError, Changed, sqlite3.Error) as exc:
        msg = str(exc) or "source changed during indexing"
        print(msg, file=sys.stderr)
        result, code = {"error": msg, "complete": False}, 2
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    else:
        for key, value in result.items():
            if key == "diagnostics":
                for d in value:
                    if "severity" in d:
                        print(f"{d['severity']} {d['ruleId']} {d['entityId']}: {d['message']}")
                        for path in d.get("sourcePaths", []):
                            print(f"  {path}")
                    else:           # evaluator diagnostics: {code, message?, ...}
                        print(f"{d.get('code', 'DIAGNOSTIC')}: " + json.dumps({k: v for k, v in d.items() if k != 'code'},
                                                                                ensure_ascii=False, sort_keys=True))
            else:
                print(key, json.dumps(value, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    sys.stderr.reconfigure(encoding="utf8")
    sys.exit(main())
