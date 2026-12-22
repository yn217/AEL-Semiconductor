import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
trace = json.loads((ROOT / "tests/contracts/ext-149-155-traceability.json").read_text(encoding="utf-8"))
roadmap_doc = json.loads((ROOT / "tests/contracts/extended-specification-roadmap.json").read_text(encoding="utf-8"))
roadmap = {i["id"]: i for i in next(v for v in roadmap_doc.values() if isinstance(v, list))}
errors = []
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
print("\n".join(errors) if errors else "OK 7 items")
sys.exit(1 if errors else 0)
