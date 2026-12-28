"""Build a reproducible SEC implementation evidence index from local Git history.

This index records changed files and focused test references. It does not
certify the issue's acceptance criteria or execute tests.
"""
import argparse
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "audit/SEC-IMPLEMENTATION-EVIDENCE.json"
COMMITS = {
    598: "e6d89afc", 599: "3933d168", 600: "eb40f428", 601: "5ff1bb8b",
    602: "c4d0892c", 603: "638e3d4a", 604: "2fd59ea0", 605: "b77b5d8d",
    606: "d169d20c", 607: "3dac70e5", 608: "016d5ab3", 609: "088dce64",
    610: "91fd3ce8", 611: "501c958d", 612: "bea6dc2e", 613: "3b70bf4a",
    614: "673deea9", 615: "545b8ebe", 616: "c50bfad9", 617: "eb980794",
    618: "4ff6521e", 619: "0c9e4fdb", 620: "66062ada", 621: "db92183b",
    622: "e9f1ecd1", 623: "8637966c", 624: "dc780661", 625: "25ac7197",
    626: "37eb6f09", 627: "8f62f62e", 628: "8f5eb29a", 629: "d7fbf6b4",
    630: "f0004640", 631: "8e723eb8", 632: "c70408b6", 633: "9eb17659",
}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True, encoding="utf8").strip()


def build():
    rows = []
    ancestors = git("rev-list", "HEAD").splitlines()
    for issue, commit in COMMITS.items():
        row = dict(issue=issue, acceptance="UNVERIFIED", commit=commit)
        if commit:
            matches = [sha for sha in ancestors if sha.startswith(commit)]
            if len(matches) != 1:
                raise ValueError("commit missing or ambiguous: " + commit)
            lines = git("show", "--format=%s", "--name-only", matches[0]).splitlines()
            files = [p for p in lines[1:] if p]
            row.update(subject=lines[0],
                       implementationFiles=[p for p in files if not p.startswith(("tests/", "audit/", "inventory/"))],
                       testFiles=[p for p in files if p.startswith("tests/")])
        rows.append(row)
    return dict(schema="sec-implementation-evidence/v1", testExecution="NOT_RUN_BY_INDEX",
                note="Related changes only. Review original acceptance criteria and execution evidence before closure.",
                issues=rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    content = json.dumps(build(), ensure_ascii=False, indent=2) + "\n"
    if args.write:
        OUTPUT.write_text(content, encoding="utf8", newline="\n")
    elif not OUTPUT.exists() or OUTPUT.read_text(encoding="utf8") != content:
        raise SystemExit("SEC evidence index differs; inspect and regenerate with --write")
    print("SEC evidence index verified")


if __name__ == "__main__":
    main()
