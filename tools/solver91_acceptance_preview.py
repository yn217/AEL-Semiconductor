"""Run the fixed §91 solver vectors against the existing finite-domain engine."""
import argparse
import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from sael.analysis.bounded_solver import reach, solve


def run_vectors():
    cases = {c["id"]: c for c in json.loads(
        (ROOT / "tests/contracts/analysis-engine-cases.json").read_text(encoding="utf-8")
    )["solver"]}
    results = []
    for case_id in ("SOL-D02", "SOL-D03"):
        case = cases[case_id]
        for kind, expected in case["expected"].items():
            if kind not in ("overlap", "gap"):
                continue
            got = solve(dict(id=case_id, kind=kind, variables={"x": {"type": "Int", "min": 0, "max": 7}},
                             queries=case["conditions"]))
            witness = got.get("witness")
            expected_witness = case["expected"].get("witness") if kind == "gap" else None
            matches = got["status"] == expected and (
                expected_witness is None or
                {k: str(v) for k, v in (witness or {}).items()} == expected_witness)
            results.append(dict(id=case_id, kind=kind, expected=expected, actual=got["status"],
                                witness=witness, matches=matches))
    transition = ["(s == 0 && next_s == 1) || (s == 1 && next_s == 2) || (s == 2 && next_s == 3)"]
    for case_id in ("SOL-D05", "SOL-D06"):
        case = cases[case_id]
        expectations = case["expected"] if isinstance(case["expected"], list) else [
            dict(bound=case["bound"], status=case["expected"]["status"])]
        for expected in expectations:
            got = reach(dict(id=case_id, states={"s": {"type": "Int", "min": 0, "max": 3}},
                             initial=[f"s == {case['initial']}"], transition=transition,
                             target=f"s == {case['target']}", bound=expected["bound"]))
            results.append(dict(id=case_id, bound=expected["bound"], expected=expected["status"],
                                actual=got["status"], witness=got.get("witness"),
                                matches=got["status"] == expected["status"]))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    results = run_vectors()
    report = dict(results=results, python=platform.python_version(), platform=platform.platform(),
                  baseSha=subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                                         capture_output=True, text=True).stdout.strip(),
                  oracleSha256=hashlib.sha256((ROOT / "tests/contracts/analysis-engine-cases.json").read_bytes()).hexdigest(),
                  command="python tools/solver91_acceptance_preview.py" +
                  (" --output " + str(args.output) if args.output else ""))
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(text + "\n")
    else:
        print(text)
    sys.exit(0 if all(r["matches"] for r in results) else 1)
