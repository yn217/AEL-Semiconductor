"""Normalize registered EDA CSV reports and compare scoped numeric constraints."""
import argparse
from collections import defaultdict
import csv
from decimal import Decimal, InvalidOperation
import io
import json
from pathlib import Path
import re

import eda_capability

UNITS = {
    "B/s": ("bandwidth", "1"), "MB/s": ("bandwidth", "1e6"), "GB/s": ("bandwidth", "1e9"),
    "MiB/s": ("bandwidth", "1048576"), "GiB/s": ("bandwidth", "1073741824"),
    "Hz": ("frequency", "1"), "kHz": ("frequency", "1e3"), "MHz": ("frequency", "1e6"), "GHz": ("frequency", "1e9"),
    "s": ("time", "1"), "ms": ("time", "1e-3"), "us": ("time", "1e-6"), "ns": ("time", "1e-9"), "ps": ("time", "1e-12"),
    "W": ("power", "1"), "mW": ("power", "1e-3"), "uW": ("power", "1e-6"),
    "mm2": ("area", "1e6"), "um2": ("area", "1"),
    "cycles": ("cycles", "1"), "count": ("count", "1"), "%": ("ratio", ".01"), "ratio": ("ratio", "1"),
}
CONTEXT = ("scope", "mode", "corner", "domain", "conditionsDigest")
OPTIONAL_CONTEXT = ("stage", "powerState")
CSV_FIELDS = ("id", "requirementId", "metric", "value", "unit", *CONTEXT, "method")


def is_sta_text_measurement_id(value):
    """Reserved IDs emitted by the unvalidated fixed STA text importer."""
    return isinstance(value, str) and re.fullmatch(r'STA-TXT-L[0-9]{6}', value) is not None


def number(value):
    try:
        n = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("Invalid numeric value") from None
    if not n.is_finite() or abs(n.adjusted()) > 100:
        raise ValueError("Numeric value outside supported range")
    return n


def compare(constraint, measurement):
    # An absent context cannot establish comparability, even when both sides omit it.
    required = ("metric", *CONTEXT, "unit")
    missing = [key for key in required if constraint.get(key) in (None, "")
               or measurement.get(key) in (None, "")]
    if missing:
        return dict(status="unknown", reasons=missing)
    mismatch = [key for key in ("metric", *CONTEXT) if constraint[key] != measurement[key]]
    mismatch += [key for key in (*OPTIONAL_CONTEXT, "clock")
                 if key in constraint and key in measurement and constraint[key] != measurement[key]]
    a, b = UNITS.get(constraint["unit"]), UNITS.get(measurement["unit"])
    if mismatch or not a or not b or a[0] != b[0]:
        return dict(status="incomparable", reasons=mismatch + ([] if a and b and a[0] == b[0] else ["unit"]))
    absent = [key for key in (*OPTIONAL_CONTEXT, "clock")
              if (key in constraint) != (key in measurement)
              or (key in constraint and (constraint[key] in (None, "") or measurement[key] in (None, "")))]
    if absent:
        return dict(status="unknown", reasons=absent)
    limit = number(constraint["value"])
    value = number(measurement["value"]) * Decimal(b[1]) / Decimal(a[1])
    op = constraint["operator"]
    if op not in ("<=", ">=", "=="):
        raise ValueError("Unsupported comparison operator")
    margin = limit - value if op == "<=" else value - limit if op == ">=" else -abs(value - limit)
    return dict(status="pass" if margin >= 0 else "fail", value=str(value), margin=str(margin), unit=constraint["unit"])


def rows(model, requirement=None):
    measurements = getattr(model, "eda_measurement_index", None)
    if measurements is None:
        measurements = defaultdict(list)
        for run in model.by_kind["EvidenceRun"]:
            if run["profileId"] != model.profile:
                continue
            for item in run.get("edaMeasurements", []):
                measurements[(item["requirementId"], item["metric"])].append((run, item))
        model.eda_measurement_index = measurements
    selected = ([model.records[requirement]] if requirement in model.records
                and model.records[requirement]["kind"] == "Requirement" else
                [] if requirement else model.by_kind["Requirement"])
    for req in selected:
        if requirement and req["id"] != requirement:
            continue
        for constraint in req.get("edaConstraints", []):
            if model.profile not in constraint["profiles"]:
                continue
            matches = measurements.get((req["id"], constraint["metric"]), [])
            base = dict(requirementId=req["id"], constraint=constraint)
            if not matches:
                yield dict(base, status="missing")
            for run, measurement in matches:
                state = getattr(model, "runs", {}).get(run["id"], "unknown")
                result = compare(constraint, measurement)
                # The raw STA importer reserves this ID namespace. Its fixed
                # text subset has no independent vendor oracle and must not
                # be presented as a validated CSV measurement.
                format_id = "sta-fixed-slack" if is_sta_text_measurement_id(measurement.get("id")) else "ael-eda-csv"
                capability = eda_capability.classify(run["tool"]["name"], run["tool"]["version"], format_id, "1")
                if state != "current" or measurement["method"] != "measured":
                    result = dict(status="informational", comparison=result, reason=state if state != "current" else "model")
                elif capability["status"] != "supported" and result["status"] in ("pass", "fail"):
                    result = dict(status="informational", comparison=result,
                                  reason=capability.get("code", "EDA-152-EXPERIMENTAL"))
                provenance = dict(tool=run["tool"], artifactId=measurement.get("artifactId"),
                                  contentHash=measurement.get("contentHash"), sourceLine=measurement.get("sourceLine"),
                                  capability=capability["status"], formatId=format_id, formatVersion="1",
                                  evidenceAccepted=False)
                yield dict(base, **result, runId=run["runId"], runState=state, measurement=measurement,
                           provenance=provenance)


def page(model, requirement=None, offset=0, size=100):
    from itertools import islice
    if not 0 <= offset <= 1_000_000 or not 1 <= size <= 100:
        raise ValueError("Invalid EDA page")
    items = list(islice(rows(model, requirement), offset, offset + size + 1))
    return dict(items=items[:size], nextOffset=offset + size if len(items) > size else None)


def diagnostic_page(model, category=None, offset=0):
    if category not in (None, "lint", "cdc", "rdc", "sta", "power", "other") or not 0 <= offset <= 1_000_000:
        raise ValueError("Invalid diagnostic page")
    index = getattr(model, "eda_diagnostic_index", None)
    if index is None:
        index = defaultdict(list)
        for run in model.by_kind["EvidenceRun"]:
            if run["profileId"] != model.profile:
                continue
            for item in run.get("edaDiagnostics", []):
                row = dict(item, runId=run["runId"], runState=getattr(model, "runs", {}).get(run["id"], "unknown"))
                if item.get("location"):
                    row["targetKind"] = model.records.get(item["location"]["artifactId"], {}).get("artifactKind")
                index[None].append(row)
                index[item["category"]].append(row)
        model.eda_diagnostic_index = index
    rows = index.get(category, [])
    return dict(items=rows[offset:offset+100], total=len(rows),
                nextOffset=offset+100 if offset+100 < len(rows) else None)


def normalize(model, template, artifact):
    import evidence
    import model_loader as loader
    run = loader.read_object(Path(template))
    loader.validate(run)
    source = model.sources.get(artifact)
    if (run["kind"] != "EvidenceRun" or run["profileId"] != model.profile or not source
            or artifact not in run["artifacts"] or artifact in model.stale
            or model.records[artifact]["artifactKind"] not in {"log", "other"}
            or run.get("edaMeasurements")):
        raise ValueError("Use a current registered report and an empty EvidenceRun template")
    items = []
    with source.path.open("rb") as stream:
        source.check(stream)
        text = io.TextIOWrapper(stream, encoding="utf-8-sig", newline="")
        try:
            reader = csv.DictReader(text)
            if reader.fieldnames not in (list(CSV_FIELDS), [*CSV_FIELDS, *OPTIONAL_CONTEXT]):
                raise ValueError("Expected CSV columns: " + ",".join(CSV_FIELDS))
            previous_line = reader.reader.line_num
            for row in reader:
                if len(items) >= 10000 or None in row or any(v is None for v in row.values()):
                    raise ValueError("Invalid or oversized EDA CSV")
                if reader.line_num != previous_line + 1:
                    raise ValueError("Multiline or blank CSV rows are unsupported")
                value = number(row["value"])
                numeric = float(value)
                if number(numeric) != value:
                    raise ValueError("Value cannot round-trip as JSON number")
                row = {key: value for key, value in row.items() if key not in OPTIONAL_CONTEXT or value}
                items.append(dict(row, value=numeric, artifactId=artifact, contentHash=source.hash,
                                  sourceLine=reader.line_num))
                previous_line = reader.line_num
            source.check(stream)
        finally:
            text.detach()
    run["edaMeasurements"] = items
    loader.validate(run)
    _, errors = evidence.validate_run(model, run, evidence.input_digests(model))
    if errors:
        raise ValueError("; ".join(msg for _, msg in errors))
    return run


def main():
    import model_loader
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--profile")
    sub = parser.add_subparsers(dest="command", required=True)
    report = sub.add_parser("compare")
    report.add_argument("--requirement")
    report.add_argument("--offset", type=int, default=0)
    imp = sub.add_parser("normalize")
    imp.add_argument("--template", required=True)
    imp.add_argument("--artifact", required=True)
    imp.add_argument("--output", required=True)
    args = parser.parse_args()
    model = model_loader.load(args.project, args.profile)
    if args.command == "compare":
        print(json.dumps(page(model, args.requirement, args.offset), ensure_ascii=True))
    else:
        run = normalize(model, args.template, args.artifact)
        with Path(args.output).open("x", encoding="utf-8") as stream:
            json.dump(run, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")


if __name__ == "__main__":
    main()
