"""Read-only EXT-155 fixed audit aggregation fixture."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from sael.analysis.consistency_audit_ledger import aggregate


def run_fixture():
    plan = {"digest": "p1", "items": {
        f"K{i:02d}": {"inputDigest": "d", "attempt": 1} for i in range(1, 53)
    }}

    def response(i, result="pass"):
        return dict(key=f"K{i:02d}", planDigest="p1", attempt=1, inputDigest="d",
                    result=result, fresh=True, evidence=True, review=True)

    responses = [response(i, "fail" if i == 3 else "pass") for i in range(1, 51)]
    return {
        "partial": aggregate(plan, responses + [response(1)]),
        "complete": aggregate(plan, [response(i) for i in range(1, 53)]),
    }


if __name__ == "__main__":
    print(json.dumps(run_fixture(), ensure_ascii=False, indent=2))
