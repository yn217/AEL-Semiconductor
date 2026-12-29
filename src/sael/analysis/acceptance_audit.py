"""Inspect acceptance evidence references. Execute only explicitly selected cases."""

from sael.project.resources import RESOURCE_ROOT
import argparse
import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import re
import subprocess
import sys

ROOT = RESOURCE_ROOT
MAP = ROOT / "tests/contracts/acceptance-evidence.json"
FOCUSED_COMPARE_CASES = {"AT-001", "AT-002", "AT-003", "AT-004", "AT-005", "AT-006"}
FOCUSED_COMPARE_SCRIPT = "browser_acceptance_compare.py"

# Each recorded flow proves only the named observations for its acceptance ID.
COMPARE_BROWSER_CHECKS = {
    "AT-001": {"Specification source selects matching requirement", "Exact RTL source span"},
    "AT-002": {"Write pointer lists all linked requirements", "Multiple reverse matches do not choose automatically",
               "Reverse selection opens specification source"},
    "AT-003": {"Exact RTL source span", "Exact RTL span ANC-RTL-WR-GUARD",
               "Exact RTL span ANC-RTL-WR-MEM", "Exact RTL span ANC-RTL-WR-PTR",
               "Multiple RTL spans preserve requirement"},
    "AT-004": {"RTL switch preserves specification scroll", "RTL switch preserves specification selection",
               "Pattern preserves requirement"},
    "AT-005": {"SVA checkpoint preserves requirement", "Pattern preserves requirement"},
    "AT-006": {"Follow disabled", "Both panes independently scroll", "Specification scroll leaves RTL unchanged",
               "Resuming follow preserves current scroll positions"},
}
RECORDED_BROWSER_CHECKS = {
    **{(case, "evidence/browser/compare-current.json"): checks for case, checks in COMPARE_BROWSER_CHECKS.items()},
    ("AT-007", "evidence/browser/at007-race.json"): {
        "Requirement list loaded", "Final requirement painted after 100 selections",
        "Later source response arrived first", "Delayed response delivered",
        "Delayed response discarded without repaint"},
    ("AT-018", "evidence/browser/at018-conflict.json"): {
        "Conflict displayed", "First write accepted, stale write rejected and approval disabled"},
    ("AT-019", "evidence/browser/at019-history.json"): {
        "Requirement search result", "Search selected requirement", "Matrix opens pattern comparison",
        "Back restores comparison state", "Forward restores pattern comparison"},
}


def browser_evidence_state(case, entry, recorded, fingerprint):
    """Validate the recorded observations before considering their freshness."""
    required = RECORDED_BROWSER_CHECKS.get((case, entry.get("recordedBrowser")))
    if not required or not isinstance(recorded, dict) or recorded.get("sourceUnchanged") is not True:
        return "invalid"
    if recorded.get("sourceFingerprint") != fingerprint:
        return "stale"
    checks, viewport = recorded.get("checks"), recorded.get("viewport")
    if (recorded.get("passed") is not True or not isinstance(checks, list) or not checks
            or not isinstance(viewport, list) or len(viewport) != 2
            or any(type(n) is not int or n <= 0 for n in viewport)
            or not isinstance(recorded.get("snapshotId"), str)
            or not re.fullmatch(r"[a-f0-9]{64}", recorded["snapshotId"])):
        return "invalid"
    names = []
    for check in checks:
        if (not isinstance(check, dict) or check.get("passed") is not True
                or not isinstance(check.get("check"), str) or not check["check"]):
            return "invalid"
        names.append(check["check"])
    if len(set(names)) != len(names) or not required <= set(names):
        return "invalid"
    if case == "AT-018" and recorded.get("statuses") != [200, 409]:
        return "invalid"
    return "current_focused"


def load_map():
    entries = json.loads(MAP.read_text("utf8"))
    acceptance = (ROOT / "docs/05-acceptance.md").read_text("utf8")
    workbench = next((ROOT / "docs").glob("07-*.md")).read_text("utf8")
    required = set(re.findall(r"\|(AT-\d{3})\|", acceptance))
    required.update(re.findall(r"\|(UIA-\d{2})\|", workbench))
    browser = (ROOT / "docs/27-browser-workbench-runtime.md").read_text("utf8")
    required.update(re.findall(r"^\s*(WEB-AT-\d{2}):", browser, re.MULTILINE))
    if set(entries) != required:
        raise ValueError(f"Acceptance IDs differ: {sorted(set(entries) ^ required)}")
    for case, entry in entries.items():
        if case.startswith("WEB-AT-") and entry.get("browserRequired") is not True:
            raise ValueError(f"{case}: browser verification required")
        if "manualEvidence" in entry:
            path = (ROOT / entry["manualEvidence"]).resolve()
            if not path.is_relative_to(ROOT / "evidence/browser") or not path.is_file():
                raise ValueError(f"{case}: invalid manual evidence")
            record = json.loads(path.read_text("utf8"))
            if record.get("case") != case or not record.get("observations"):
                raise ValueError(f"{case}: invalid manual evidence record")
        if "recordedBrowser" in entry:
            path = (ROOT / entry["recordedBrowser"]).resolve()
            if not path.is_relative_to(ROOT / "evidence/browser") or not path.is_file():
                raise ValueError(f"{case}: invalid browser evidence")
        if "focusedUnit" in entry:
            focus = entry["focusedUnit"]
            module = focus.get("module")
            selectors = focus.get("selectors")
            if ("focusedTest" in entry or module not in entry["tests"]
                    or not module.startswith("test_") or not module.endswith(".py")
                    or not isinstance(selectors, list) or not selectors
                    or len(set(selectors)) != len(selectors)
                    or not all(isinstance(s, str) and re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*\.test_[A-Za-z_0-9]+", s)
                               for s in selectors)):
                raise ValueError(f"{case}: invalid focused unit selection")
        if "focusedTest" in entry:
            if (entry["focusedTest"] != FOCUSED_COMPARE_SCRIPT or case not in FOCUSED_COMPARE_CASES
                    or not (ROOT / "tests" / FOCUSED_COMPARE_SCRIPT).is_file()):
                raise ValueError(f"{case}: invalid focused test")
        for name in entry["tests"]:
            path = ROOT / "tests" / name
            if path.parent != ROOT / "tests" or not path.is_file() or path.suffix not in {".py", ".mjs", ".cjs"}:
                raise ValueError(f"{case}: invalid test reference {name}")
            if name.startswith("test_"):
                tree = ast.parse(path.read_text("utf8"))
                if not any(isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
                           for node in ast.walk(tree)):
                    raise ValueError(f"{case}: no test methods in {name}")
    return entries


def command(name):
    if name.startswith("test_") and name.endswith(".py"):
        return [sys.executable, str(ROOT / "unittest_evidence.py"), name]
    if name.endswith((".mjs", ".cjs")):
        return ["node", str(ROOT / "tests" / name)]
    return [sys.executable, str(ROOT / "tests" / name)]


def portable_command(argv):
    """Record reproducible commands without publishing local user paths."""
    result = []
    for index, arg in enumerate(argv):
        if index == 0 and arg == sys.executable:
            result.append("python")
            continue
        path = Path(arg)
        if path.is_absolute() and path.is_relative_to(ROOT):
            result.append(path.relative_to(ROOT).as_posix())
        else:
            result.append(arg)
    return result


def evidence_fingerprint():
    """Identify the checked source tree, excluding caches and generated output."""
    files = list(ROOT.glob("*.py"))
    files.extend(ROOT / name for name in ("README.md", "AGENTS.md", "requirements.txt", "pyproject.toml") if (ROOT / name).is_file())
    for folder in ("src", "schemas", "api", "db", "viewer", "contracts", "docs", "tests", "examples"):
        files.extend(p for p in (ROOT / folder).rglob("*") if p.is_file()
                     and not any(part in {"__pycache__", ".sael-cache", "benchmarks", "node_modules"} or part.endswith(".egg-info")
                                 for part in p.relative_to(ROOT).parts)
                     and p.suffix.lower() in {".py", ".js", ".mjs", ".cjs", ".css", ".html", ".json",
                                             ".yaml", ".yml", ".sv", ".svh", ".md", ".sql",
                                             ".cpp", ".c", ".h", ".hpp", ".txt", ".ps1", ".sh",
                                             ".png", ".svg", ".jpg", ".webp", ".markdown",
                                             ".v", ".vh", ".vcd", ".sdc", ".xdc", ".f",
                                             ".vhd", ".vhdl", ".pdf", ".docx", ".xml", ".tcl"})
    digest = hashlib.sha256()
    for path in sorted(set(files)):
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
        with path.open("rb") as stream:
            content = hashlib.sha256()
            while chunk := stream.read(1024 * 1024):
                content.update(chunk)
        digest.update(content.digest())
    return digest.hexdigest()


def focused_evidence_state(case, entry, recorded, fingerprint):
    """Check execution provenance without granting acceptance approval."""
    if not isinstance(recorded, dict) or recorded.get("sourceUnchanged") is not True:
        return "invalid"
    if (recorded.get("sourceFingerprint") != fingerprint or
            recorded.get("finalSourceFingerprint") != fingerprint):
        return "stale"
    focus = entry.get("focusedUnit")
    result = recorded.get("cases", {}).get(case, {})
    if not focus or result.get("focusedUnit") != focus or result.get("acceptance") != "unverified":
        return "invalid"
    executions = result.get("executions", [])
    if len(executions) != 1:
        return "invalid"
    execution = executions[0]
    command_expected = ["python", "unittest_evidence.py", focus["module"], *focus["selectors"]]
    counts = execution.get("counts", {})
    if (execution.get("test") != focus["module"] or execution.get("scope") != "focused"
            or execution.get("command") != command_expected or execution.get("exitCode") != 0
            or execution.get("executionComplete") is not True
            or type(counts.get("run")) is not int or counts["run"] != len(focus["selectors"])
            or any(counts.get(k) != 0 for k in
                   ("skipped", "failures", "errors", "expectedFailures", "unexpectedSuccesses"))):
        return "invalid"
    return "current_focused"


def recorded_focused_state(case, entry, fingerprint):
    if not re.fullmatch(r"AT-\d{3}", case) or "focusedUnit" not in entry:
        return "missing"
    path = ROOT / "evidence/core" / (case.lower().replace("-", "") + "-focused-current.json")
    try:
        return focused_evidence_state(case, entry, json.loads(path.read_text("utf8")), fingerprint)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return "missing_or_invalid"


def manual_keyboard_state(case, record, fingerprint):
    """Validate the recorded keyboard path without granting accessibility approval."""
    if case != "AT-023" or not isinstance(record, dict) or record.get("case") != case:
        return "invalid"
    if record.get("sourceFingerprint") != fingerprint or record.get("sourceUnchanged") is not True:
        return "stale"
    if not re.fullmatch(r"[a-f0-9]{64}", str(record.get("snapshotId", ""))):
        return "invalid"
    observations = record.get("observations", [])
    if len(observations) != 8 or not all(isinstance(item, dict) for item in observations):
        return "invalid"
    actions = [item.get("action") for item in observations]
    if actions != ["Tab to specification mapped row", "Return", "Tab to RTL mapped row", "Return",
                   "Tab to related requirement", "Return", "Tab to back", "Return"]:
        return "invalid"
    if (not all(observations[i].get("focusVisible") is True and observations[i].get("outlineStyle") != "none"
                and observations[i].get("outlineStyle") for i in (0, 2, 4, 6))
            or not all(type(observations[i].get("tabsFromPrevious")) is int
                       and observations[i]["tabsFromPrevious"] > 0 for i in (0, 2, 4, 6))
            or not all(observations[i].get("requirement") and type(observations[i].get("sourceLine")) is int
                       and observations[i]["sourceLine"] > 0 for i in (1, 5, 7))
            or observations[5].get("requirement") not in (observations[3].get("relatedRequirements") or [])
            or observations[7].get("requirement") != observations[1].get("requirement")):
        return "invalid"
    return "current_focused"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", metavar="ID", help="Run the referenced checks for one acceptance ID")
    parser.add_argument("--report", type=Path, help="Write the inventory or execution report as JSON")
    parser.add_argument("--recorded", action="store_true", help="Inspect saved focused evidence without running tests")
    args = parser.parse_args()
    entries = load_map()
    if args.run and args.run not in entries:
        parser.error("Unknown acceptance ID")
    selected = {args.run: entries[args.run]} if args.run else entries
    report = {"generatedAt": datetime.now(timezone.utc).isoformat(), "cases": {}}
    failed = False
    if args.run or args.report or args.recorded:
        report["sourceFingerprint"] = evidence_fingerprint()
        report["environment"] = {"platform": platform.platform(), "python": platform.python_version()}
    if args.run and not entries[args.run]["tests"]:
        parser.error("No automated checks are mapped for this acceptance ID")
    if args.run and (entries[args.run].get("recordedBrowser") or entries[args.run].get("browserRequired")):
        parser.error("Run the embedded-browser probe and record its report for this case")
    for case, entry in selected.items():
        result = dict(entry, acceptance="unverified", executions=[])
        if entry.get("browserRequired") and not entry.get("recordedBrowser"):
            result["browserEvidenceState"] = "missing"
            result["browserEvidenceCurrent"] = False
        if args.recorded:
            result["focusedEvidenceState"] = recorded_focused_state(case, entry, report["sourceFingerprint"])
            if entry.get("manualEvidence"):
                try:
                    record = json.loads((ROOT / entry["manualEvidence"]).read_text("utf8"))
                    result["manualEvidenceState"] = manual_keyboard_state(case, record, report["sourceFingerprint"])
                except (OSError, ValueError, TypeError, KeyError, AttributeError):
                    result["manualEvidenceState"] = "missing_or_invalid"
        if entry.get("recordedBrowser") and "sourceFingerprint" in report:
            recorded = json.loads((ROOT / entry["recordedBrowser"]).read_text("utf8"))
            state = browser_evidence_state(case, entry, recorded, report["sourceFingerprint"])
            result["browserEvidenceState"] = state
            result["browserEvidenceCurrent"] = state == "current_focused"
        if args.run:
            focus = entry.get("focusedUnit")
            names = ([focus["module"]] if focus else [entry["focusedTest"]]
                     if entry.get("focusedTest") else entry["tests"])
            for name in names:
                argv = command(name)
                if focus:
                    argv.extend(focus["selectors"])
                if entry.get("focusedTest"):
                    argv.extend(["--case", case])
                started = datetime.now(timezone.utc).isoformat()
                structured = name.startswith("test_") and name.endswith(".py")
                proc = subprocess.run(argv, cwd=ROOT, check=False, capture_output=structured,
                                      text=True, encoding="utf8", errors="replace")
                execution = {"test": name, "command": portable_command(argv), "commandForm": "repository-relative",
                             "startedAt": started,
                             "endedAt": datetime.now(timezone.utc).isoformat(), "exitCode": proc.returncode}
                if entry.get("focusedTest") or focus:
                    execution["scope"] = "focused"
                    result["notRun"] = [test for test in entry["tests"] if not focus or test != name]
                if structured:
                    marker = "SAEL_UNITTEST_RESULT="
                    lines = proc.stdout.splitlines()
                    records = [line[len(marker):] for line in lines if line.startswith(marker)]
                    print("\n".join(line for line in lines if not line.startswith(marker)))
                    print(proc.stderr, file=sys.stderr, end="")
                    try:
                        counts = json.loads(records[0]) if len(records) == 1 else {}
                        complete = (counts["run"] > 0 and all(counts[k] == 0 for k in
                            ("skipped", "failures", "errors", "expectedFailures", "unexpectedSuccesses")))
                    except (ValueError, KeyError, TypeError):
                        counts, complete = {}, False
                    execution["counts"] = counts
                    execution["executionComplete"] = complete
                    failed |= not complete
                result["executions"].append(execution)
                failed |= proc.returncode != 0
        report["cases"][case] = result
        print(case, "checks=" + str(len(entry["tests"])), "review=" + entry["review"],
              *(["focused=" + result["focusedEvidenceState"]] if args.recorded else []),
              *(["manual=" + result["manualEvidenceState"]] if "manualEvidenceState" in result else []))
    if args.run:
        report["finalSourceFingerprint"] = evidence_fingerprint()
        report["sourceUnchanged"] = report["sourceFingerprint"] == report["finalSourceFingerprint"]
        if not report["sourceUnchanged"]:
            failed = True
            print("Source changed during execution; evidence is invalid.", file=sys.stderr)
    if args.report:
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
