"""REM-051: SoC fixture inventory (SOCFX-D01/D07) and runner for system-integration-oracles.json.

Candidate contract only; soc status only reports whether examples/soc_eval exists; nothing is executed.
"""

from sael.project.resources import RESOURCE_ROOT
import json, math, sys
from pathlib import Path

ROOT = RESOURCE_ROOT
ORACLES = ROOT / "tests" / "contracts" / "system-integration-oracles.json"
IPS = {"sync_fifo": "MVP", "async_fifo": "M3", "axi_write_arbiter": "M3", "l2_mshr": "M5", "noc_credit": "M5"}
ARTIFACTS = ("specs", "rtl", "verif")


def inventory(root=ROOT):
    ips = []
    for name, stage in IPS.items():
        base = Path(root) / "examples" / name
        found = {a: sorted(p.name for p in (base / a).glob("*") if p.is_file()) if (base / a).is_dir() else [] for a in ARTIFACTS}
        ips.append({"id": name, "stage": stage, "artifacts": found,
                    "missing": [a for a in ARTIFACTS if not found[a]], "independentAcceptance": "not_run"})
    soc = Path(root) / "examples" / "soc_eval"
    return {"fixtureId": "sael_eval_soc", "stage": "M5", "executionStatus": "not_run",
            "soc": {"status": "present" if soc.is_dir() else "not_implemented"}, "ips": ips,
            "note": "DEMO/not_run entries are excluded from achievements"}


def valid_evidence_count(evidence):
    return sum(1 for e in evidence if e.get("result") == "pass" and e.get("freshness") != "stale" and not e.get("synthetic"))


def nearest_rank(values, q):
    s = sorted(values)
    return s[max(1, math.ceil(q * len(s))) - 1]


def evaluate(case_id, i):
    if case_id in ("EDA-D04", "EDA-D05"):
        if i["existingDigest"] == i["incomingDigest"]:
            return {"duplicateRun": False, "operation": "idempotent"}
        return {"httpStatus": 409, "existingUnchanged": True}
    if case_id == "MIG-D03":
        return {"mixedGenerationPublished": False if not i["newGenerationValidated"] else None}
    if case_id == "EXT-D01":
        return {"autoReveal": False, "status": "stale" if i["artifactDigest"] != i["currentDigest"] else "current"}
    if case_id == "SCALE-D03":
        return {"p95Ms": nearest_rank(i["sortedElapsedMs"], i["quantile"])}
    if case_id == "SEC-D04":
        return {"externalRequests": 0 if not i["allowExternal"] else None}
    if case_id == "BKP-D03":
        return {"activate": i["manifestDigest"] == i["observedDigest"]}
    if case_id == "REL-D01":
        return {"decision": "ready" if all(s == "pass" for s in i["mustStatuses"]) else "not_ready"}
    if case_id == "REL-D03":
        return {"validEvidenceCount": valid_evidence_count(i["evidence"])}
    if case_id == "REL-D07":
        return {"approved": i["actor"] != "ai" and i["requestedDecision"] == "approved"}
    raise KeyError(case_id)


def run(path=ORACLES):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    results = []
    for c in data["cases"]:
        try:
            got = evaluate(c["id"], c["input"])
            ok = all(got.get(k) == v for k, v in c["expected"].items())
        except KeyError:
            got, ok = None, False
        results.append({"id": c["id"], "status": "pass" if ok else "fail", "actual": got})
    return results


if __name__ == "__main__":
    res = run()
    print(json.dumps({"inventory": inventory(), "oracles": res}, ensure_ascii=False, indent=1))
    sys.exit(0 if all(r["status"] == "pass" for r in res) else 1)
