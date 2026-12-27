"""Import unrecorded, explicitly linked crosswalk evidence as unverified references."""
import argparse
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
CROSSWALKS = ("docs/mvp-implementation-evidence-crosswalk.md", "docs/post-mvp-implementation-evidence-crosswalk.md")
LINKS = "management/requirements/evidence-links.json"
PATH = re.compile(r"`([^`\n]+\.(?:py|js|mjs|sv|css|html))`|\[[^\]\n]+\]\(([^)\s]+)\)")
ID = re.compile(r"^\| ((?:PRD|AT|UIA|DEV|REM)-\d+) \|")


def additions(root=ROOT):
    from tools.dir08_path_map import move_map
    moves = move_map()
    matrix = json.loads((root / "docs/readiness-trace-matrix.json").read_text(encoding="utf8"))
    ids = {item["id"] for key in ("requirements", "acceptance", "devTasks", "remaining") for item in matrix[key]}
    result = {}
    lines = ((source, line) for source in CROSSWALKS for line in (root / source).read_text(encoding="utf8").splitlines())
    for source, line in lines:
        match = ID.match(line)
        if not match or match[1] not in ids:
            continue
        iid = match[1]
        files, tests = set(), set()
        for m in PATH.finditer(line):
            raw = m[1] or m[2]
            if ":" in raw or raw.startswith("#"):
                continue
            raw = unquote(raw.split("#", 1)[0])
            path = (root / raw if m[1] else root / Path(source).parent / raw).resolve()
            try:
                rel = path.relative_to(root.resolve()).as_posix()
            except ValueError:
                continue
            rel = moves.get(rel, (rel, None))[0] if not path.is_file() else rel
            if not (root / rel).is_file() or Path(rel).suffix not in {".py", ".js", ".mjs", ".sv", ".css", ".html"}:
                continue
            (tests if rel.startswith("tests/") else files).add(rel)
        issues = sorted(set(re.findall(r"github\.com/yn217/AEL--Semiconductor/issues/(\d+)", line)))
        if not files and not tests and not issues:
            continue
        entry = dict(id=iid, implementation=dict(files=sorted(files), completeness="partial"),
                     tests=[dict(path=p, command=(f"python -m unittest discover -s {Path(p).parent.as_posix()} -p {Path(p).name}"
                                                  if Path(p).name.startswith("test_") else f"python {p}"),
                                 result="not_run") for p in sorted(tests)],
                     issues=[int(n) for n in issues], prs=[], source=source,
                     note="Static crosswalk references only; implementation coverage and current execution require review.")
        if iid in result:
            raise ValueError(f"Duplicate crosswalk ID: {iid}")
        result[iid] = entry
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="append missing records, preserving existing decisions")
    args = parser.parse_args()
    path = ROOT / LINKS
    data = json.loads(path.read_text(encoding="utf8"))
    known = {e["id"] for e in data["entries"]}
    missing = [entry for iid, entry in sorted(additions().items()) if iid not in known]
    if args.apply and missing:
        data["entries"].extend(missing)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n")
    print(f"Unrecorded crosswalk IDs: {len(missing)}" + (" (appended)" if args.apply else ""))


if __name__ == "__main__":
    main()
