"""Read-only EXT-157 fixture probe. No authentication or external connection."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from sael.core.subscription_status import read_status


def run_fixture():
    base = dict(routeId="fake-cli", method="cli", authenticated=True,
                contractActive=True, usageAllowed=True)
    cases = {
        "available": base,
        "unconnected": dict(base, authenticated=False),
        "out-of-terms": dict(base, usageAllowed=False),
        "unsupported": dict(base, method="web-scrape"),
        "paid-fallback": dict(base, paidApiFallback=True),
    }
    return {name: read_status(report) for name, report in cases.items()}


if __name__ == "__main__":
    print(json.dumps(run_fixture(), ensure_ascii=False, indent=2))
