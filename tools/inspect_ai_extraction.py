"""Read-only SEC-009–018 inspection and local candidate validation.

No provider calls, ledger writes, approvals or test execution are performed.
Run with python -m tools.inspect_ai_extraction --help.
"""
import argparse
import ast
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import sael  # initializes checkout compatibility imports
import ai_structured_output
import extraction_compare
import extraction_review
import output_completeness

SECTIONS = {
    9: ("ai_task_planner", "planner_workbench"),
    10: ("token_budget", "planner_budget"),
    11: ("run_ledger", "run_workbench"),
    12: ("output_completeness", "output_completeness_store"),
    13: ("ai_structured_output", "ai_structured_output_store"),
    14: ("source_evidence_links", "evidence_workbench"),
    15: ("negative_decision", "negative_workbench"),
    16: ("analysis_pass", "pass_workbench"),
    17: ("extraction_compare", "compare_workbench"),
    18: ("extraction_review", "review_workbench"),
}
MAX_BYTES = 2 * 1024 * 1024


def bounded_read(path, maximum=MAX_BYTES):
    with Path(path).open("rb") as stream:
        raw = stream.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError("input exceeds inspection size limit")
    return raw


def read_json(path):
    return ai_structured_output.parse_strict(bounded_read(path).decode("utf-8-sig"),
        ai_structured_output.Policy(max_record_bytes=MAX_BYTES, max_total_bytes=MAX_BYTES))


def audit(first=9, last=18):
    if not 9 <= first <= last <= 18:
        raise ValueError("range must be within SEC-009–018")
    references = {}
    candidates = {path for n in range(first, last + 1) for name in SECTIONS[n]
                  for path in (ROOT / "tests").glob("test_" + name + "*.py")}
    for path in candidates:
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for node in ast.walk(tree):
            names = ([a.name for a in node.names] if isinstance(node, ast.Import) else
                     [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            for name in names:
                references.setdefault(name.split(".")[0], set()).add(path.name)
    rows = []
    for number in range(first, last + 1):
        modules = []
        for name in SECTIONS[number]:
            path = ROOT / (name + ".py")
            tree = ast.parse(path.read_text(encoding="utf-8-sig")) if path.exists() else None
            symbols = [] if tree is None else [
                {"name": n.name, "line": n.lineno} for n in tree.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                and not n.name.startswith("_")]
            modules.append(dict(module=name, exists=path.exists(), symbols=symbols,
                                directTests=sorted(references.get(name, ()))))
        rows.append(dict(section=f"SEC-{number:03}", modules=modules,
                         acceptance="NOT_EXECUTED"))
    return dict(sections=rows, mode="STATIC_READ_ONLY",
                testDiscovery="NAME_PREFIX_AND_DIRECT_IMPORT")


def inspect_output(manifest, raw, finish=None, structured=False):
    if not isinstance(manifest, dict):
        raise ValueError("manifest must be an object")
    if structured:
        return ai_structured_output.ingest(raw, manifest)
    return output_completeness.safe_check_output(manifest, raw.decode("utf-8-sig"), finish)


def inspect_review(bundle):
    obligations = bundle["obligations"]
    by_id = {o["reviewObligationId"]: o for o in obligations}
    if len(by_id) != len(obligations):
        raise ValueError("duplicate review obligation")
    result = bundle["result"]
    errors = extraction_review.validate_result(result, by_id, bundle["inputDigests"],
                                                set(bundle["sourceEvidenceIds"]))
    return dict(valid=not errors, errors=errors, semanticApproval=False)


def review_input(bundle):
    obligation = bundle["obligation"]
    package = extraction_review.build_input(obligation, bundle["source"],
        requirements=bundle.get("requirements", ()), context=bundle.get("context", ()),
        prior=bundle.get("prior"))
    if not extraction_review.check_blind_isolation(package, bundle.get("excludedTexts", ())):
        raise ValueError("blind input contains excluded material")
    return dict(package=package, isolation="UNVERIFIED", semanticApproval=False)


def compare(bundle):
    left, rights = bundle["left"], bundle["rights"]
    if not isinstance(rights, list) or not 1 <= len(rights) <= 100:
        raise ValueError("one to 100 right-hand candidates required")
    assumptions = bundle.get("assumptions", ())
    pairs = [extraction_compare.compare_pair(left, right, assumptions) for right in rights]
    return dict(pairs=pairs, decomposition=extraction_compare.compare_one_to_many(left, rights, assumptions),
                semanticApproval=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    a = commands.add_parser("audit", help="Inspect a bounded SEC range without writing files")
    a.add_argument("--first", type=int, default=9)
    a.add_argument("--last", type=int, default=18)
    m = commands.add_parser("task-manifest", help="Read an active task's output-check manifest")
    for name in ("root", "snapshot", "profile", "task", "attempt"):
        m.add_argument("--" + name, required=True)
    o = commands.add_parser("output", help="Check a local output against a manifest")
    o.add_argument("--manifest", required=True)
    o.add_argument("--raw", required=True)
    o.add_argument("--finish", help="Optional local JSON provider finish metadata")
    o.add_argument("--structured", action="store_true", help="Run structured contract ingestion")
    r = commands.add_parser("review", help="Validate a local independent-review result bundle")
    r.add_argument("--bundle", required=True)
    b = commands.add_parser("review-input", help="Prepare a local review input without invoking a model")
    b.add_argument("--bundle", required=True)
    c = commands.add_parser("compare", help="Compare explicitly selected structured candidates")
    c.add_argument("--bundle", required=True)
    args = parser.parse_args()
    try:
        if args.command == "audit":
            result = audit(args.first, args.last)
        elif args.command == "task-manifest":
            import run_workbench
            _, shard = run_workbench.load(Path(args.root), args.snapshot, args.profile, args.task)
            task = next(t for t in shard["plan"]["tasks"] if t["taskId"] == args.task)
            result, _ = run_workbench.output_manifest(shard, task, args.attempt)
        elif args.command == "output":
            result = inspect_output(read_json(args.manifest), bounded_read(args.raw),
                                    read_json(args.finish) if args.finish else None, args.structured)
        elif args.command == "review":
            result = inspect_review(read_json(args.bundle))
        elif args.command == "review-input":
            result = review_input(read_json(args.bundle))
        else:
            result = compare(read_json(args.bundle))
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, KeyError, StopIteration, OSError, UnicodeError, ai_structured_output.Reject) as error:
        parser.exit(2, f"inspection failed: {error}\n")


if __name__ == "__main__":
    main()
