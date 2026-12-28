"""DIR-08: post-reorganisation regression runner.

Runs each verification stage as a subprocess and writes a per-OS JSON report.
A stage whose prerequisite is missing is recorded as "not-run" with the reason;
it is never reported as passed.

Usage:
  python tools/regression_suite.py [--report PATH] [--stage ID ...] [--list] [--strict]
Exit code: 1 if any stage failed (or, with --strict, was not run).
"""
import argparse
from functools import lru_cache
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
sys.path.insert(0, ROOT)
from tools.dir08_path_map import current_path, move_map
from tools.regression_provenance import collect as collect_provenance


@lru_cache(maxsize=1)
def test_move_map():
    return move_map()


def unittest_file(name):
    # Discovery rooted at tests alone can silently collect zero tests after a move.
    path = current_path("tests/" + name, test_move_map())
    return [PY, "-m", "unittest", "discover", "-s",
            os.path.dirname(path), "-p", os.path.basename(path)]


def need_module(mod):
    return None if importlib.util.find_spec(mod) else "python module not installed: " + mod


def need_tool(tool):
    return None if shutil.which(tool) else "executable not on PATH: " + tool


def need_browser():
    missing = need_module("playwright")
    if missing:
        return missing
    if sys.platform == "win32" or shutil.which("microsoft-edge") or shutil.which("msedge"):
        return None
    return "msedge channel not available on this OS (browser tests launch channel=msedge)"


def node_tests():
    d = os.path.join(ROOT, "tests")
    return sorted("tests/" + n for n in os.listdir(d) if n.endswith(".test.mjs"))


# (id, kind, argv, prerequisite-check or None)
STAGES = [
    ("links", "link", [PY, "tools/audit_spec_links.py"], None),
    ("import-boundary", "import", unittest_file("test_import_boundary.py"), None),
    ("viewer-static-imports", "import", unittest_file("test_viewer_static_imports.py"), None),
    ("package-migration", "import", unittest_file("test_package_migration.py"), None),
    ("startup", "startup", unittest_file("test_serve_launch.py"), None),
    ("cli-offline", "cli", unittest_file("test_offline_cli_reproducible.py"), None),
    ("api-read", "api", unittest_file("test_api_read.py"), None),
    ("api-error-contract", "api", unittest_file("test_api_error_contract.py"), None),
    ("api-openapi-routes", "api", unittest_file("test_openapi_routes_served.py"), None),
    ("mcp", "mcp", unittest_file("test_mcp.py"), None),
    ("contract-runner-plan", "contract-runner", unittest_file("test_contract_runner_plan.py"), None),
    ("contract-execution", "contract-runner",
     [PY, "-m", "unittest", "discover", "-s", "tests/readiness", "-p", "test_contract_execution.py"], None),
    ("rtl-oracle-async-fifo", "rtl", unittest_file("test_async_fifo_rtl_oracle.py"), None),
    ("rtl-oracle-noc-credit", "rtl", unittest_file("test_noc_credit_rtl_oracle.py"), None),
    ("rtl-oracle-l2-mshr", "rtl", unittest_file("test_l2_mshr_rtl_oracle.py"), None),
    ("rtl-oracle-axi-write-arbiter", "rtl", unittest_file("test_axi_write_arbiter_rtl_oracle.py"), None),
    ("viewer-node", "viewer", ["node", "--test"] + node_tests(), lambda: need_tool("node")),
    ("browser-e2e", "browser", [PY, "tests/browser_three_pane.py"], need_browser),
    ("ledger-dir", "ledger", unittest_file("test_dir_inventory.py"), None),
    ("ledger-path-map", "ledger", unittest_file("test_dir08_path_map.py"), None),
    ("ledger-dir06-followup", "ledger", [PY, "-m", "tools.dir06_followup_check"], None),
    ("unit-dir06-followup", "unit", [PY, "-m", "unittest", "discover", "-s", "tests/unit"], None),
    ("ledger-management", "ledger", [PY, "tools/build_progress_ledger.py", "--check"], None),
]


def run_stage(stage_id, kind, argv, prereq, timeout):
    missing = prereq() if prereq else None
    if missing:
        return {"id": stage_id, "kind": kind, "status": "not-run", "reason": missing}
    env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    start = time.time()
    discovery = argv[1:4] == ["-m", "unittest", "discover"]
    command = [*argv, "-v"] if discovery and "-v" not in argv else argv
    try:
        p = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"id": stage_id, "kind": kind, "status": "fail", "reason": "timeout %ss" % timeout,
                "command": " ".join(command)}
    except OSError as e:
        return {"id": stage_id, "kind": kind, "status": "not-run", "reason": "cannot launch: %s" % e}
    tail = (p.stdout + p.stderr).strip().splitlines()[-(40 if p.returncode else 5):]
    if (argv[1:4] == ["-m", "unittest", "discover"]
            and re.search(r"\bRan 0 tests?\b", p.stdout + p.stderr)):
        return {"id": stage_id, "kind": kind, "status": "fail",
                "reason": "unittest discovery collected no tests",
                "command": " ".join(command), "tail": tail}
    if p.returncode == 0 and discovery:
        skipped = re.search(r"\bOK \(skipped=(\d+)", p.stdout + p.stderr)
        if skipped:
            reasons = sorted(set(re.findall(r"\.\.\. skipped ['\"](.+?)['\"](?:\r?$)",
                                            p.stdout + p.stderr, re.MULTILINE)))
            detail = ": " + "; ".join(reasons) if reasons else ""
            return {"id": stage_id, "kind": kind, "status": "not-run",
                    "reason": "%s unittest cases skipped; stage incomplete%s" % (skipped.group(1), detail),
                    "command": " ".join(command), "tail": tail}
    return {"id": stage_id, "kind": kind, "status": "pass" if p.returncode == 0 else "fail",
            "returncode": p.returncode, "seconds": round(time.time() - start, 1),
            "command": " ".join(command), "tail": tail}


def summarize(results):
    counts = {"pass": 0, "fail": 0, "not-run": 0}
    for r in results:
        counts[r["status"]] += 1
    return counts


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", default=None)
    ap.add_argument("--stage", action="append", default=[])
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--strict", action="store_true", help="treat not-run as failure")
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--baseline", help="Git commit for the change report, defaults to the DIR-01 ledger baseline")
    args = ap.parse_args(argv)
    if args.list:
        for sid, kind, _, _ in STAGES:
            print(sid, kind)
        return 0
    known = {s[0] for s in STAGES}
    unknown = [s for s in args.stage if s not in known]
    if unknown:
        print("unknown stage:", *unknown, file=sys.stderr)
        return 2
    provenance = collect_provenance(ROOT, args.baseline)
    if args.baseline and provenance["status"] != "available":
        print("baseline unavailable:", provenance["reason"], file=sys.stderr)
        return 2
    selected = [s for s in STAGES if not args.stage or s[0] in args.stage]
    results = [run_stage(*s, timeout=args.timeout) for s in selected]
    report = {
        "schema": "dir08-regression-report/v1",
        "os": platform.system(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "provenance": provenance,
        "summary": summarize(results),
        "stages": results,
    }
    for r in results:
        print("%-24s %-8s %s" % (r["id"], r["status"], r.get("reason", "")))
    if args.report:
        with open(args.report, "w", encoding="utf-8", newline="\n") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
            f.write("\n")
    c = report["summary"]
    print("summary:", json.dumps(c))
    return 1 if c["fail"] or (args.strict and (c["not-run"] or provenance["status"] != "available")) else 0


if __name__ == "__main__":
    sys.exit(main())
