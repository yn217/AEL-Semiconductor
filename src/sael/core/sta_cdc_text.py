"""Read-only static import of a fixed-format STA/CDC text report into edaDiagnostics.

Only this module's fixed line format is parsed (not a verified vendor format).
No Tcl/UPF is executed. Unrecognized lines are counted, never guessed.

Accepted format (UTF-8, at most 16 MiB):
  # tool: <name>            required, must equal the run template tool name
  # version: <version>      required, must equal the run template tool version
  # conditions: <text>      required, non-empty; recorded in the summary file
  # category: <sta|cdc|rdc>   required, must match the selected category
  ERROR|WARNING|INFO [<rule>] <message> [@ <file>:<line>]
Each header may appear once. Any other line, including STA path lines such as
"slack (...)" and Tcl/UPF, is listed as unsupported and not executed.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re

import evidence
import model_loader as loader
from sarif_adapter import registered_location

MAX_BYTES = 16 * 1024**2
MAX_RESULTS = 10000
LEVELS = {"ERROR": "error", "WARNING": "warning", "INFO": "note"}
HEADER = re.compile(r"^#\s*(tool|version|conditions|category):\s*(.+?)\s*$", re.I)
RESULT = re.compile(r"^(ERROR|WARNING|INFO)\s+\[([A-Za-z0-9_.-]{1,256})\]\s+(.+?)(?:\s+@\s+(\S+):(\d+))?\s*$")


def parse(raw):
    header, results, unsupported = {}, [], []
    for number, line in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        m = HEADER.match(line)
        if m:
            if m.group(1).lower() in header:
                raise ValueError(f"Duplicate header at line {number}")
            header[m.group(1).lower()] = m.group(2)
            continue
        m = RESULT.match(line)
        if m:
            results.append((number, *m.groups()))
        else:
            unsupported.append(number)
    return header, results, unsupported


def normalize(model, template, artifact, category):
    manifest, unsupported, _ = normalize_with_summary(model, template, artifact, category)
    return manifest, unsupported


def normalize_with_summary(model, template, artifact, category):
    if category not in {"cdc", "rdc", "sta"}:
        raise ValueError("Category must be cdc, rdc or sta")
    manifest = loader.read_object(Path(template))
    loader.validate(manifest)
    source = model.sources.get(artifact)
    if (manifest["kind"] != "EvidenceRun" or manifest["profileId"] != model.profile or not source
            or artifact not in manifest["artifacts"] or artifact in model.stale
            or model.records[artifact]["artifactKind"] not in {"log", "other"} or manifest.get("edaDiagnostics")):
        raise ValueError("Use a registered current text report and an empty EvidenceRun template")
    with source.path.open("rb") as stream:
        source.check(stream)
        raw = stream.read(min(source.stamp[2] + 1, MAX_BYTES + 1))
        source.check(stream)
    if len(raw) > MAX_BYTES:
        raise ValueError("Report exceeds 16 MiB")
    if hashlib.sha256(raw).hexdigest() != source.hash:
        raise ValueError("Report content hash differs from the registered source")
    header, results, unsupported = parse(raw)
    tool = manifest["tool"]
    if header.get("tool") != tool["name"] or header.get("version") != tool["version"]:
        raise ValueError("Report tool/version header differs from the run template")
    if header.get("category", "").lower() != category:
        raise ValueError("Report category header differs from the selected category")
    conditions = header.get("conditions", "").strip()
    if not conditions:
        raise ValueError("Report conditions header is required")
    if len(results) > MAX_RESULTS:
        raise ValueError("Report exceeds 10,000 results")
    paths = {r["path"].replace("\\", "/"): aid for aid, r in model.records.items()
             if r["kind"] == "Artifact" and aid in model.sources and aid not in model.stale}
    items = []
    for index, (number, level, rule, message, file, line) in enumerate(results):
        if len(message) > 4096:
            raise ValueError(f"Message too long at line {number}")
        item = dict(id=f"TXT-L{number:06d}", category=category, ruleId=rule, level=LEVELS[level],
                    resultKind="unknown", message=message, artifactId=artifact, contentHash=source.hash,
                    reportPointer=f"/runs/0/results/{index}", suppressionPresent=False,
                    locationCount=1 if file else 0)
        if file:
            target = registered_location(model, {}, {"uri": file}, paths)
            if target and 1 <= int(line) <= model.sources[target].lines:
                item["location"] = dict(artifactId=target, contentHash=model.sources[target].hash, line=int(line))
            else:
                item["unresolvedLocation"] = file[:512]
        items.append(item)
    manifest["edaDiagnostics"] = items
    loader.validate(manifest)
    _, errors = evidence.validate_run(model, manifest, evidence.input_digests(model))
    if errors:
        raise ValueError("; ".join(message for _, message in errors))
    conditions_digest = hashlib.sha256(conditions.encode("utf8")).hexdigest()
    run_digest = hashlib.sha256(json.dumps(manifest, sort_keys=True, ensure_ascii=False,
                                            separators=(",", ":")).encode("utf8")).hexdigest()
    summary = dict(artifactId=artifact, contentHash=source.hash, category=category,
                   format="ael-diagnostic-text:1", vendorCompatibility="unverified",
                   snapshotId=model.snapshot_id, profileId=model.profile,
                   conditionsDigest=conditions_digest, runDigest=run_digest,
                   sourceLines={f"TXT-L{number:06d}": number for number, *_ in results},
                   tool=dict(name=tool["name"], version=tool["version"]), conditions=conditions,
                   resultCount=len(items), unresolvedLocationCount=sum("unresolvedLocation" in i for i in items),
                   unsupportedLineCount=len(unsupported), unsupportedLines=unsupported,
                   notExecuted=["Tcl", "UPF"])
    return manifest, unsupported, summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--profile")
    parser.add_argument("--template", required=True)
    parser.add_argument("--artifact", required=True)
    parser.add_argument("--category", required=True, choices=["cdc", "rdc", "sta"])
    parser.add_argument("--output", required=True)
    parser.add_argument("--summary-output")
    args = parser.parse_args()
    model = loader.load(args.project, args.profile)
    run, unsupported, summary = normalize_with_summary(model, args.template, args.artifact, args.category)
    summary_path = Path(args.summary_output or args.output + ".summary.json")
    paths = [Path(args.output), summary_path]
    created = []
    try:
        for path, value in zip(paths, (run, summary)):
            with path.open("x", encoding="utf-8") as stream:
                created.append(path)
                json.dump(value, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
    except BaseException:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise
    if unsupported:
        print(f"unsupported lines skipped: {len(unsupported)} (first: {unsupported[:20]})")


if __name__ == "__main__":
    main()
