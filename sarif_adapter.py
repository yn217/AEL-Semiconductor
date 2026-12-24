"""Read-only SARIF 2.1.0 diagnostic normalization for registered reports."""
import argparse
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
from urllib.parse import unquote, urlsplit

import domain_model
import eda_capability
import evidence
import model_loader as loader

MAX_BYTES = 16 * 1024**2
LEVELS = {"error", "warning", "note", "none"}
KINDS = {"fail", "review", "open", "pass", "notApplicable", "informational"}


def registered_location(model, run, loc, paths):
    if "index" in loc and "uri" not in loc:
        index = loc["index"]
        artifacts = run.get("artifacts", [])
        if type(index) is not int or not 0 <= index < len(artifacts):
            return None
        loc = artifacts[index].get("location", {})
    uri = loc.get("uri", "")
    if not isinstance(uri, str) or loc.get("uriBaseId"):
        return None
    parsed = urlsplit(uri)
    path = unquote(parsed.path)
    if (parsed.scheme or parsed.netloc or parsed.query or parsed.fragment or "\\" in path
            or PureWindowsPath(path).anchor or PurePosixPath(path).is_absolute()
            or ".." in PurePosixPath(path).parts):
        return None
    return paths.get(str(PurePosixPath(path)))


def analysis_succeeded(run):
    """SARIF invocations[].executionSuccessful; None when not stated for every invocation."""
    invocations = run.get("invocations")
    flags = [i.get("executionSuccessful") if isinstance(i, dict) else None for i in invocations] \
        if isinstance(invocations, list) and invocations else [None]
    if any(f is False for f in flags):
        return False
    return True if all(f is True for f in flags) else None


def normalize(model, template, artifact, category):
    return normalize_with_status(model, template, artifact, category)[0]


def normalize_with_status(model, template, artifact, category):
    """(manifest, import_status). Import success and analysis success are reported separately; no safety claim."""
    manifest, run = _normalize(model, template, artifact, category)
    return manifest, domain_model.import_status(True, analysis_succeeded(run), manifest["edaDiagnostics"])


def _normalize(model, template, artifact, category):
    if category not in {"lint", "cdc", "rdc", "sta", "power", "other"}:
        raise ValueError("Invalid diagnostic category")
    manifest = loader.read_object(Path(template))
    loader.validate(manifest)
    source = model.sources.get(artifact)
    if (manifest["kind"] != "EvidenceRun" or manifest["profileId"] != model.profile or not source
            or artifact not in manifest["artifacts"] or artifact in model.stale
            or model.records[artifact]["artifactKind"] not in {"log", "other"} or manifest.get("edaDiagnostics")):
        raise ValueError("Use a registered current SARIF report and an empty EvidenceRun template")
    with source.path.open("rb") as stream:
        source.check(stream)
        raw = stream.read(min(source.stamp[2] + 1, MAX_BYTES + 1))
        source.check(stream)
    if len(raw) > MAX_BYTES:
        raise ValueError("SARIF exceeds 16 MiB")
    report = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=loader.unique)
    if (report.get("version") != "2.1.0" or len(report.get("runs", [])) != 1
            or report.get("inlineExternalProperties")):
        raise ValueError("Expected one self-contained SARIF 2.1.0 run")
    run = report["runs"][0]
    if run.get("externalPropertyFileReferences") or not isinstance(run.get("results"), list):
        raise ValueError("External or absent SARIF results are unsupported")
    driver = run.get("tool", {}).get("driver", {})
    version = driver.get("semanticVersion") or driver.get("version")
    if driver.get("name") != manifest["tool"]["name"] or version != manifest["tool"]["version"]:
        raise ValueError("SARIF tool name/version differs from the run template")
    if eda_capability.classify(driver.get("name"), version, "sarif", report["version"])["status"] == "unsupported":
        raise ValueError("EDA-152-E01 unsupported_version: SARIF tool product or version unknown")
    paths = {r["path"].replace("\\", "/"): aid for aid, r in model.records.items()
             if r["kind"] == "Artifact" and aid in model.sources and aid not in model.stale}
    rules = driver.get("rules", [])
    items = []
    if len(run["results"]) > 10000:
        raise ValueError("SARIF exceeds 10,000 results")
    for index, result in enumerate(run["results"]):
        rule = result.get("ruleId", "")
        ri = result.get("ruleIndex")
        if not rule and type(ri) is int and 0 <= ri < len(rules):
            rule = rules[ri].get("id", "")
        message = result.get("message", {}).get("text")
        if not isinstance(message, str) or not message or len(message) > 4096:
            raise ValueError("SARIF result requires plain text message of at most 4096 characters")
        level, kind = result.get("level", "unknown"), result.get("kind", "unknown")
        item = dict(id=f"SARIF-{index:06d}", category=category, ruleId=rule,
            level=level if level in LEVELS else "unknown", resultKind=kind if kind in KINDS else "unknown",
            message=message, artifactId=artifact, contentHash=source.hash,
            reportPointer=f"/runs/0/results/{index}", suppressionPresent=bool(result.get("suppressions")),
            locationCount=len(result.get("locations", [])))
        locations = result.get("locations", [])
        if locations:
            physical = locations[0].get("physicalLocation", {})
            loc = physical.get("artifactLocation", {})
            target = registered_location(model, run, loc, paths)
            line = physical.get("region", {}).get("startLine")
            if target and type(line) is int and 1 <= line <= model.sources[target].lines:
                item["location"] = dict(artifactId=target, contentHash=model.sources[target].hash, line=line)
            else:
                item["unresolvedLocation"] = str(loc.get("uri", "unresolved"))[:512] or "unresolved"
        items.append(item)
    manifest["edaDiagnostics"] = items
    loader.validate(manifest)
    _, errors = evidence.validate_run(model, manifest, evidence.input_digests(model))
    if errors:
        raise ValueError("; ".join(message for _, message in errors))
    return manifest, run


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--profile")
    parser.add_argument("--template", required=True)
    parser.add_argument("--artifact", required=True)
    parser.add_argument("--category", required=True, choices=["lint", "cdc", "rdc", "sta", "power", "other"])
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    model = loader.load(args.project, args.profile)
    run, status = normalize_with_status(model, args.template, args.artifact, args.category)
    with Path(args.output).open("x", encoding="utf-8") as stream:
        json.dump(run, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps(status))


if __name__ == "__main__":
    main()
