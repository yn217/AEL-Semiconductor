"""Validate docs/48 9.1 performance data-type candidates (Metric, Workload,
MeasurementWindow, Measurement). Candidates only; no value is inferred."""
from functools import lru_cache
import json
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA = Path(__file__).resolve().parent / "schemas/performance-contract-candidate.schema.json"


@lru_cache(maxsize=1)
def validator():
    return Draft202012Validator(json.loads(SCHEMA.read_text("utf8")))


def check_records(records, profile, snapshot_id):
    """Return {id: {"status", "errors"}}. status: valid | invalid | stale | unjudged.

    stale: record profile/snapshot differs from the current one.
    unjudged: Measurement whose metricRef is not a current valid Metric, or
    whose value is not a known quantity.
    """
    out, by_id = {}, {}
    for index, r in enumerate(records):
        rid = r.get("id") if isinstance(r, dict) else None
        errs = sorted(e.message for e in validator().iter_errors(r))
        key = rid if isinstance(rid, str) else "#%d" % index
        if key in out:
            out[key] = {"status": "invalid", "errors": out[key]["errors"] + errs + ["duplicate id"]}
            by_id.pop(key, None)
            continue
        out[key] = {"status": "invalid" if errs else "valid", "errors": errs}
        if not errs:
            by_id[key] = r
            if r["profileId"] != profile or r["baseSnapshotId"] != snapshot_id:
                out[key]["status"] = "stale"
    for rid, r in by_id.items():
        if r["kind"] != "Measurement" or out[rid]["status"] != "valid":
            continue
        metric = by_id.get(r["metricRef"])
        if metric is None or metric["kind"] != "Metric" or out[r["metricRef"]]["status"] != "valid":
            out[rid] = {"status": "unjudged", "errors": ["metricRef unresolved"]}
        elif r["value"]["state"] != "known":
            out[rid] = {"status": "unjudged", "errors": ["value " + r["value"]["state"]]}
    return out
