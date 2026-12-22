"""EDA Adapter import state machine (docs/93 8.2): validate, parse, normalize, check, commit."""
import csv
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json

from eda_report import UNITS

STATES = ("received", "validated", "parsed", "normalized", "checked", "committed")
CSV_COLUMNS = ("metric", "value", "unit", "instance", "requirementId")


def manifest_digest(manifest):
    data = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def parse_csv(data):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    if reader.fieldnames != list(CSV_COLUMNS):
        raise ValueError("Expected CSV columns: " + ",".join(CSV_COLUMNS))
    return [dict(row, rawLocator=dict(line=reader.line_num)) for row in reader]


PARSERS = {"csv": parse_csv}


class Run:
    def __init__(self):
        self.path = ["received"]
        self.diagnostics = []
        self.out_of_scope = []
        self.raw_refs = []
        self.records = []
        self.failed = None

    def fail(self, stage, code, message, **extra):
        self.failed = stage
        self.diagnostics.append(dict(stage=stage, code=code, message=message, **extra))

    def enter(self, state):
        self.path.append(state)

    def skip(self, record, reason):
        self.out_of_scope.append(dict(rawArtifactRef=record["rawArtifactRef"], rawLocator=record["rawLocator"], reason=reason))
        self.diagnostics.append(dict(stage="checked", code=reason, rawLocator=record["rawLocator"]))

    def result(self, dry_run, **extra):
        state = "failed" if self.failed else "partial" if self.out_of_scope else self.path[-1]
        return dict(state=state, status=200, complete=state in ("committed", "partial"), dryRun=dry_run,
                    stages=list(self.path), failedStage=self.failed, diagnostics=self.diagnostics,
                    outOfScope=self.out_of_scope, rawArtifacts=self.raw_refs, records=self.records, **extra)


def _validate_files(run, manifest, files, capability, max_bytes, complete):
    """Order: path, capacity, hash, version; then format."""
    if not complete:
        return run.fail("validated", "truncated", "Import was cut off; not accepted as a completion report")
    declared = manifest.get("inputArtifacts", [])
    for art in declared:
        rel = art.get("relativePath", "")
        parts = rel.replace("\\", "/").split("/")
        if not rel or rel.startswith(("/", "\\")) or ":" in parts[0] or ".." in parts or rel not in files:
            return run.fail("validated", "path", "Unsafe or missing artifact path", relativePath=rel)
    for art in declared:
        rel, data = art["relativePath"], files[art["relativePath"]]
        if max_bytes is not None and len(data) > max_bytes:
            return run.fail("validated", "capacity", "Artifact exceeds size limit", relativePath=rel)
        if len(data) < art.get("byteLength", len(data)):
            return run.fail("validated", "truncated", "Artifact shorter than declared", relativePath=rel)
        if len(data) != art.get("byteLength") or hashlib.sha256(data).hexdigest() != art.get("sha256"):
            return run.fail("validated", "hash", "Artifact length or sha256 mismatch", relativePath=rel)
    if (capability["adapterId"] != manifest.get("adapterId")
            or manifest.get("toolVersion") not in capability["supportedToolVersions"]):
        return run.fail("validated", "unsupported", "Tool version not declared by adapter capability")
    for art in declared:
        if art.get("format") not in capability["formatVersions"] or art["format"] not in PARSERS:
            return run.fail("validated", "unsupported", "Unsupported format", relativePath=art["relativePath"])
        run.raw_refs.append(dict(artifactRef=art["artifactRef"], relativePath=art["relativePath"], sha256=art["sha256"]))
    run.enter("validated")


def _parse(run, manifest, files):
    for art in manifest["inputArtifacts"]:
        try:
            rows = PARSERS[art["format"]](files[art["relativePath"]])
        except (ValueError, UnicodeDecodeError) as error:
            return run.fail("parsed", "parse", str(error), relativePath=art["relativePath"])
        run.records += [dict(row, rawArtifactRef=art["artifactRef"]) for row in rows]
    run.enter("parsed")


def _normalize(run):
    out = []
    for rec in run.records:
        unit = UNITS.get(rec["unit"])
        try:
            value = Decimal(rec["value"])
            if not value.is_finite():
                raise InvalidOperation
        except InvalidOperation:
            value = None
        if unit is None or value is None:
            out.append(dict(rec, unitKnown=False))
            continue
        out.append(dict(rec, unitKnown=True, quantity=unit[0], normalizedValue=str(value * Decimal(unit[1])),
                        originalValue=rec["value"], originalUnit=rec["unit"]))
    run.records = out
    run.enter("normalized")


def _check(run, manifest, context):
    """Order: unit, instance, snapshot/profile, reference."""
    kept = []
    for rec in run.records:
        if not rec["unitKnown"]:
            run.skip(rec, "unit")
        elif rec["instance"] not in context["instances"]:
            run.skip(rec, "instance")
        else:
            kept.append(rec)
    run.records = kept
    if manifest.get("snapshotId") != context["snapshotId"] or manifest.get("profileId") != context["profileId"]:
        return run.fail("checked", "snapshot-profile", "Snapshot or profile differs from current context")
    for rec in kept:
        if rec["requirementId"] not in context["references"]:
            return run.fail("checked", "reference", "Dangling reference", requirementId=rec["requirementId"])
    run.enter("checked")


def import_report(manifest, files, capability, context, store, dry_run=False, max_bytes=None, complete=True):
    """Run one import. Only a non-dry-run reaching committed/partial changes `store`."""
    key = manifest.get("runId") or manifest["importId"]
    digest = manifest_digest(manifest)
    prior = store.get(key)
    if prior:
        if prior["manifestDigest"] != digest:
            return dict(state="failed", status=409, complete=False, dryRun=dry_run,
                        existingDigest=prior["manifestDigest"],
                        diagnostics=[dict(stage="received", code="conflict",
                                          message="Same ID with different manifest digest")])
        return dict(prior["result"], replayed=True, dryRun=dry_run)
    run = Run()
    for step in (lambda: _validate_files(run, manifest, files, capability, max_bytes, complete),
                 lambda: _parse(run, manifest, files), lambda: _normalize(run),
                 lambda: _check(run, manifest, context)):
        step()
        if run.failed:
            break
    if not run.failed:
        run.enter("committed")
    result = run.result(dry_run, manifestDigest=digest, snapshotId=manifest.get("snapshotId"),
                        profileId=manifest.get("profileId"))
    if not run.failed and not dry_run:
        store[key] = dict(manifestDigest=digest, result=result)
    return result


def judgment(result, context):
    """Evidence from another snapshot/profile is history only; incomplete evidence is unknown."""
    if result["state"] not in ("committed", "partial"):
        return "unknown"
    if result["snapshotId"] != context["snapshotId"] or result["profileId"] != context["profileId"]:
        return "history"
    return "current" if result["state"] == "committed" else "unknown"
