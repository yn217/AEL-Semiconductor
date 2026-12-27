import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PRODUCT_STATUSES = {"candidate", "partial"}


def load_roadmap():
    roadmap_doc = json.loads((ROOT / "tests/contracts/extended-specification-roadmap.json").read_text(encoding="utf-8"))
    return {i["id"]: i for i in next(v for v in roadmap_doc.values() if isinstance(v, list))}


def problems(trace, roadmap, record):
    errors = []
    entries = {i["extId"]: i for i in record["integrations"]}
    ids = [i["id"] for i in trace["items"]]
    if ids != [f"EXT-{n}" for n in range(149, 156)]:
        errors.append(f"ids: {ids}")
    for item in trace["items"]:
        rid = item["id"]
        if roadmap.get(rid, {}).get("contractRef") != item["spec"]:
            errors.append(f"{rid}: spec differs from roadmap")
        for p in [item["spec"], *item["productCode"], *item["evidence"]]:
            if not (ROOT / p).is_file():
                errors.append(f"{rid}: missing {p}")
        if item["productImplementation"] == "none_found" and item["productCode"]:
            errors.append(f"{rid}: none_found but productCode listed")
        if item["productImplementation"] != "none_found" and not item["productCode"]:
            errors.append(f"{rid}: implementation claimed without productCode")
        if item["independentAcceptance"] != "not_done":
            errors.append(f"{rid}: independent acceptance cannot be asserted here")
        if roadmap.get(rid, {}).get("status") != "proposed":
            errors.append(f"{rid}: roadmap status changed")
        if item["commit"] != trace["baseCommit"]:
            errors.append(f"{rid}: commit differs from baseCommit")
        entry = entries.get(rid)
        if entry is None:
            errors.append(f"{rid}: missing from extension-integration-evidence")
            continue
        if item["productImplementation"] != entry["productStatus"]:
            errors.append(f"{rid}: productImplementation differs from productStatus")
        if set(item["productCode"]) != set(entry["implementedFiles"]):
            errors.append(f"{rid}: productCode differs from implementedFiles")
        missing_tests = set(entry["tests"]) - set(item["evidence"])
        if missing_tests:
            errors.append(f"{rid}: evidence lacks tests {sorted(missing_tests)}")
    return errors


def commit_exists(commit):
    result = subprocess.run(["git", "cat-file", "-e", f"{commit}^{{commit}}"], cwd=ROOT, capture_output=True)
    return result.returncode == 0


if __name__ == "__main__":
    trace = json.loads((ROOT / "tests/contracts/ext-149-155-traceability.json").read_text(encoding="utf-8"))
    record = json.loads((ROOT / "tests/contracts/extension-integration-evidence.json").read_text(encoding="utf-8"))
    errors = problems(trace, load_roadmap(), record)
    if not commit_exists(trace["baseCommit"]):
        errors.append(f"baseCommit not found: {trace['baseCommit']}")
    print("\n".join(errors) if errors else "OK 7 items")
    sys.exit(1 if errors else 0)
