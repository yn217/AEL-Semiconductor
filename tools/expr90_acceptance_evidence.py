"""Run the fixed expression oracle and create a new local evidence file on request."""
import argparse
import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from sael.core.expr_eval import evaluate_condition, oracle_verdict

ORACLE = ROOT / "tests/contracts/analysis-engine-cases.json"


def run_oracle():
    raw = ORACLE.read_bytes()
    cases = json.loads(raw)["expression"]
    results = []
    for case in cases:
        result = evaluate_condition(case["expr"])
        results.append({"id": case["id"], "expected": case["expected"], "result": result,
                        "verdict": oracle_verdict(case, result)})
    return {"oracleSha256": hashlib.sha256(raw).hexdigest(), "cases": results}


def save_new(path, report):
    """Create a new report only. Existing source, databases and reports cannot be overwritten."""
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                         capture_output=True, text=True).stdout.strip()
    report = dict(run_oracle(), environment={"python": platform.python_version(),
                  "platform": platform.platform()}, baseSha=sha,
                  command="python tools/expr90_acceptance_evidence.py --output " + str(args.output))
    save_new(args.output, report)
    passed = sum(r["verdict"] == "pass" for r in report["cases"])
    print(f"{passed}/{len(report['cases'])} oracle cases passed; evidence: {args.output}")
    return 0 if passed == len(report["cases"]) else 1


if __name__ == "__main__":
    sys.exit(main())
