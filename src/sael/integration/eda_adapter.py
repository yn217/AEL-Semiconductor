"""EDA adapter boundary (docs/93 8.1) and import state machine (docs/93 8.2).

Capability declaration, import manifest, raw/normalized evidence checks, and validate/parse/normalize/check/commit.

Also: per-requirement tool-evidence summary and runner gate.

Read-only. Nothing here executes tools or guesses semantics; unknown input yields unsupported/unknown/errors.
"""
import csv
from copy import deepcopy
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
import re

import eda_report
from eda_report import UNITS

CAPABILITY_FIELDS = ("adapterId", "adapterVersion", "toolName", "supportedToolVersions", "formatVersions",
                     "artifactKinds", "metrics", "readOnly", "limitations")
MANIFEST_FIELDS = ("importId", "adapterId", "adapterVersion", "toolVersion", "snapshotId", "profileId",
                   "compileDigest", "inputArtifacts", "requestedKinds")
RAW_FIELDS = ("artifactRef", "relativePath", "byteLength", "sha256", "format", "mediaType")
EVIDENCE_FIELDS = ("kind", "recordRef", "rawArtifactRef", "rawLocator", "unit", "quality", "diagnostics",
                   "scopeDigest")
SHA256 = re.compile(r"[0-9a-f]{64}")
LIST_FIELDS = ("supportedToolVersions", "formatVersions", "artifactKinds", "metrics", "limitations")


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _missing(obj, fields):
    return [f for f in fields if f not in obj] if isinstance(obj, dict) else list(fields)


def validate_capability(cap):
    errors = [f"missing {f}" for f in _missing(cap, CAPABILITY_FIELDS)]
    if errors:
        return errors
    for f in ("adapterId", "adapterVersion", "toolName"):
        if not _text(cap[f]):
            errors.append(f"invalid {f}")
    for f in LIST_FIELDS:
        if not isinstance(cap[f], list) or not all(_text(v) for v in cap[f]):
            errors.append(f"invalid {f}")
    if cap["readOnly"] is not True:
        errors.append("readOnly must be true for initial adapters")
    return errors


def supports(cap, toolName, toolVersion, formatVersion, artifactKind):
    """Exact-match support check. toolName alone never yields 'supported'."""
    errors = validate_capability(cap)
    if errors:
        return dict(status="unknown", reasons=errors)
    if isinstance(formatVersion, str) and formatVersion.lower().startswith("fsdb"):
        return dict(status="unsupported", reasons=["FSDB requires canonical SDK/conversion"])
    if cap["toolName"] != toolName:
        return dict(status="unsupported", reasons=["toolName"])
    reasons = [name for name, ok in (("toolVersion", toolVersion in cap["supportedToolVersions"]),
                                     ("formatVersion", formatVersion in cap["formatVersions"]),
                                     ("artifactKind", artifactKind in cap["artifactKinds"])) if not ok]
    return dict(status="unsupported", reasons=reasons) if reasons else dict(status="supported", reasons=[])


def validate_raw_artifact(raw, data=None):
    """Return (errors, complete). With data, byteLength and sha256 are checked; a mismatch is incomplete."""
    errors = [f"missing {f}" for f in _missing(raw, RAW_FIELDS)]
    if errors:
        return errors, False
    path = raw["relativePath"]
    if not _text(path) or path.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", path) \
            or ".." in path.replace("\\", "/").split("/"):
        errors.append("unsafe relativePath")
    if not isinstance(raw["byteLength"], int) or isinstance(raw["byteLength"], bool) or raw["byteLength"] < 0:
        errors.append("invalid byteLength")
    if not isinstance(raw["sha256"], str) or not SHA256.fullmatch(raw["sha256"]):
        errors.append("invalid sha256")
    for f in ("artifactRef", "format", "mediaType"):
        if not _text(raw[f]):
            errors.append(f"invalid {f}")
    complete = not errors
    if data is not None and not errors:
        if len(data) != raw["byteLength"]:
            errors.append("byteLength mismatch (truncated or changed)")
            complete = False
        elif hashlib.sha256(data).hexdigest() != raw["sha256"]:
            errors.append("sha256 mismatch")
            complete = False
    elif data is None:
        complete = False
    return errors, complete


def validate_manifest(manifest, cap, snapshot_id=None, profile_id=None):
    errors = [f"missing {f}" for f in _missing(manifest, MANIFEST_FIELDS)]
    if errors:
        return errors
    for f in ("importId", "adapterId", "adapterVersion", "toolVersion", "snapshotId", "profileId", "compileDigest"):
        if not _text(manifest[f]):
            errors.append(f"invalid {f}")
    if "runId" in manifest and not _text(manifest["runId"]):
        errors.append("invalid runId")
    cap_errors = validate_capability(cap)
    if cap_errors:
        return errors + ["capability: " + e for e in cap_errors]
    if manifest["adapterId"] != cap["adapterId"] or manifest["adapterVersion"] != cap["adapterVersion"]:
        errors.append("adapter mismatch")
    if manifest["toolVersion"] not in cap["supportedToolVersions"]:
        errors.append("unsupported toolVersion")
    if snapshot_id is not None and manifest["snapshotId"] != snapshot_id:
        errors.append("snapshot mismatch")
    if profile_id is not None and manifest["profileId"] != profile_id:
        errors.append("profile mismatch")
    kinds = manifest["requestedKinds"]
    if not isinstance(kinds, list) or not kinds or not all(_text(k) for k in kinds):
        errors.append("invalid requestedKinds")
    else:
        errors += [f"unsupported kind {k}" for k in kinds if k not in cap["artifactKinds"]]
    inputs = manifest["inputArtifacts"]
    if not isinstance(inputs, list) or not inputs:
        errors.append("invalid inputArtifacts")
    else:
        refs = set()
        for i, raw in enumerate(inputs):
            errs, _ = validate_raw_artifact(raw)
            errors += [f"inputArtifacts[{i}]: {e}" for e in errs]
            ref = raw.get("artifactRef") if isinstance(raw, dict) else None
            if isinstance(ref, str) and ref in refs:
                errors.append(f"duplicate artifactRef {ref}")
            if isinstance(ref, str):
                refs.add(ref)
    return errors


def manifest_digest(manifest):
    blob = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(blob.encode("ascii")).hexdigest()


def register(registry, manifest):
    """Idempotent registration keyed by runId (importId when absent). Same key, different digest -> 409."""
    key = manifest.get("runId") or manifest["importId"]
    digest = manifest_digest(manifest)
    known = registry.get(key)
    if known is None:
        registry[key] = digest
        return dict(status=201, result="created", digest=digest)
    if known == digest:
        return dict(status=200, result="idempotent", digest=digest)
    return dict(status=409, result="conflict", digest=digest, existing=known)


def validate_evidence(item, raw_refs):
    """Check a NormalizedEvidence record; rawLocator must point at a preserved original position."""
    errors = [f"missing {f}" for f in _missing(item, EVIDENCE_FIELDS)]
    if errors:
        return errors
    for f in ("kind", "recordRef", "rawArtifactRef", "scopeDigest"):
        if not _text(item[f]):
            errors.append(f"invalid {f}")
    if not _text(item["rawArtifactRef"]) or item["rawArtifactRef"] not in raw_refs:
        errors.append("unknown rawArtifactRef")
    loc = item["rawLocator"]
    has_pos = isinstance(loc, dict) and any(
        isinstance(loc.get(k), int) and not isinstance(loc.get(k), bool) and loc[k] >= 1
        for k in ("line", "record"))
    if not has_pos:
        errors.append("rawLocator needs line or record position")
    if item["unit"] is not None and not _text(item["unit"]):
        errors.append("invalid unit")
    if not _text(item["quality"]):
        errors.append("invalid quality")
    if not isinstance(item["diagnostics"], list):
        errors.append("invalid diagnostics")
    return errors


def convert(value, unit, target, units):
    """Convert with a registered unit table, keeping the original value and unit. Unknown units -> unknown."""
    a, b = units.get(unit), units.get(target)
    if not a or not b or a[0] != b[0]:
        return dict(status="unknown", original=dict(value=str(value), unit=unit))
    try:
        converted = eda_report.number(value) * Decimal(a[1]) / Decimal(b[1])
    except (ValueError, InvalidOperation):
        return dict(status="unknown", original=dict(value=str(value), unit=unit))
    return dict(status="converted", value=str(converted), unit=target, original=dict(value=str(value), unit=unit))


STATES = ("received", "validated", "parsed", "normalized", "checked", "committed")
MAX_REPORT_BYTES = 16 * 1024 * 1024
CSV_COLUMNS = ("metric", "value", "unit", "instance", "requirementId")


def parse_csv(data):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    if reader.fieldnames != list(CSV_COLUMNS):
        raise ValueError("Expected CSV columns: " + ",".join(CSV_COLUMNS))
    rows = []
    previous = reader.line_num
    for row in reader:
        if len(rows) >= 100000:
            raise ValueError("CSV record limit exceeded")
        if None in row or any(value is None for value in row.values()):
            raise ValueError("CSV record has an unexpected number of fields")
        if reader.line_num != previous + 1:
            raise ValueError("Multiline or blank CSV records are unsupported")
        rows.append(dict(row, rawLocator=dict(line=reader.line_num)))
        previous = reader.line_num
    return rows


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
        return dict(state=state, status=422 if self.failed else 200, complete=state == "committed", dryRun=dry_run,
                    stages=list(self.path), failedStage=self.failed, diagnostics=self.diagnostics,
                    outOfScope=self.out_of_scope, rawArtifacts=self.raw_refs, records=self.records, **extra)


def _deferred(error):
    return error == "adapter mismatch" or error.startswith("unsupported") or error.endswith("unsafe relativePath")


def _validate_files(run, manifest, files, capability, max_bytes, complete):
    """Order: truncated, manifest shape, path, capacity, hash, version/kind; then format."""
    if not complete:
        return run.fail("validated", "truncated", "Import was cut off; not accepted as a completion report")
    manifest_errors = validate_manifest(manifest, capability)
    shape = [e for e in manifest_errors if not _deferred(e)]
    if shape:
        return run.fail("validated", "manifest", "Invalid ImportManifest or capability", errors=shape)
    declared = manifest["inputArtifacts"]
    for art in declared:
        rel = art.get("relativePath", "")
        if not isinstance(rel, str) or "\0" in rel:
            return run.fail("validated", "path", "Invalid artifact path")
        parts = rel.replace("\\", "/").split("/")
        if not rel or rel.startswith(("/", "\\")) or ":" in parts[0] or ".." in parts or rel not in files:
            return run.fail("validated", "path", "Unsafe or missing artifact path", relativePath=rel)
    # Preserve declared source references on subsequent hash/version failures.
    # These are manifest declarations, and are not evidence of a verified file.
    run.raw_refs.extend({f: art[f] for f in RAW_FIELDS} for art in declared)
    if sum(len(files[art["relativePath"]]) for art in declared
           if isinstance(files[art["relativePath"]], bytes)) > max_bytes:
        return run.fail("validated", "capacity", "Import exceeds size limit")
    for art in declared:
        rel, data = art["relativePath"], files[art["relativePath"]]
        if not isinstance(data, bytes):
            return run.fail("validated", "artifact", "Artifact must be bytes", relativePath=rel)
        if max_bytes is not None and len(data) > max_bytes:
            return run.fail("validated", "capacity", "Artifact exceeds size limit", relativePath=rel)
        if len(data) < art.get("byteLength", len(data)):
            return run.fail("validated", "truncated", "Artifact shorter than declared", relativePath=rel)
        if len(data) != art.get("byteLength") or hashlib.sha256(data).hexdigest() != art.get("sha256"):
            return run.fail("validated", "hash", "Artifact length or sha256 mismatch", relativePath=rel)
    unsupported = [e for e in manifest_errors if e == "adapter mismatch" or e.startswith("unsupported")]
    if unsupported:
        return run.fail("validated", "unsupported", "Not declared by adapter capability", errors=unsupported)
    for art in declared:
        if str(art["format"]).lower().startswith("fsdb"):
            return run.fail("validated", "unsupported",
                            "FSDB is only accepted through a canonical SDK/conversion (docs/61)",
                            relativePath=art["relativePath"])
        if art["format"] not in capability["formatVersions"] or art["format"] not in PARSERS:
            return run.fail("validated", "unsupported", "Unsupported format", relativePath=art["relativePath"])
    run.enter("validated")


def _parse(run, manifest, files):
    for art in manifest["inputArtifacts"]:
        try:
            rows = PARSERS[art["format"]](files[art["relativePath"]])
        except (ValueError, UnicodeDecodeError, csv.Error) as error:
            return run.fail("parsed", "parse", str(error), relativePath=art["relativePath"])
        run.records += [dict(row, rawArtifactRef=art["artifactRef"]) for row in rows]
    if not run.records:
        return run.fail("parsed", "empty", "Report contains no records")
    run.enter("parsed")


def _normalize(run):
    out = []
    for rec in run.records:
        unit = UNITS.get(rec["unit"])
        try:
            value = eda_report.number(rec["value"])
        except ValueError:
            value = None
        if unit is None or value is None:
            out.append(dict(rec, unitKnown=False, normalizationError="unknown unit" if unit is None else "invalid value"))
            continue
        base_unit = next(name for name, (quantity, scale) in UNITS.items()
                         if quantity == unit[0] and Decimal(scale) == 1)
        out.append(dict(rec, unitKnown=True, quantity=unit[0], normalizedUnit=base_unit,
                        normalizedValue=str(value * Decimal(unit[1])),
                        originalValue=rec["value"], originalUnit=rec["unit"]))
    run.records = out
    run.enter("normalized")


def _check(run, manifest, context, capability):
    """Order: unit, instance, snapshot/profile, reference."""
    if (not isinstance(context, dict) or not _text(context.get("snapshotId"))
            or not _text(context.get("profileId")) or not isinstance(context.get("instances"), (list, set, tuple))
            or not isinstance(context.get("references"), (list, set, tuple))):
        return run.fail("checked", "context", "Current scope, instances and references are required")
    kept = []
    for rec in run.records:
        if not rec["unitKnown"]:
            run.skip(rec, "unit")
            run.diagnostics[-1]["detail"] = rec["normalizationError"]
        elif rec["instance"] not in context["instances"]:
            run.skip(rec, "instance")
        elif not _text(rec["metric"]):
            run.skip(rec, "evidence")
        elif rec["metric"] not in capability["metrics"]:
            run.skip(rec, "metric")
        else:
            kept.append(rec)
    run.records = kept
    if manifest.get("snapshotId") != context["snapshotId"] or manifest.get("profileId") != context["profileId"]:
        return run.fail("checked", "snapshot-profile", "Snapshot or profile differs from current context")
    if "compileDigest" in context and manifest.get("compileDigest") != context["compileDigest"]:
        return run.fail("checked", "compile-digest", "Compile digest differs from current context")
    for rec in kept:
        if rec["requirementId"] not in context["references"]:
            return run.fail("checked", "reference", "Dangling reference", requirementId=rec["requirementId"])
    run.enter("checked")


def _shape(run, manifest):
    """Emit NormalizedEvidence records; a record that fails the shape check is out of scope, not committed."""
    out = []
    for rec in run.records:
        scope = json.dumps([manifest["snapshotId"], manifest["profileId"], manifest["compileDigest"],
                            rec["instance"], rec["requirementId"]], separators=(",", ":"), ensure_ascii=True)
        identity = json.dumps([manifest_digest(manifest), rec["rawArtifactRef"], rec["rawLocator"]["line"]],
                              separators=(",", ":")).encode("ascii")
        item = dict(rec, kind=rec["metric"], recordRef="NE-" + hashlib.sha256(identity).hexdigest(),
                    unit=rec["originalUnit"], quality="normalized", diagnostics=[],
                    scopeDigest=hashlib.sha256(scope.encode("ascii")).hexdigest())
        if validate_evidence(item, {r["artifactRef"] for r in run.raw_refs}):
            run.skip(rec, "evidence")
        else:
            out.append(item)
    run.records = out


def import_report(manifest, files, capability, context, store, dry_run=False, max_bytes=None, complete=True,
                  tool_error=None):
    """Run one import. Only a non-dry-run reaching committed/partial changes `store`."""
    if not isinstance(manifest, dict) or not isinstance(files, dict):
        run = Run()
        run.fail("validated", "manifest", "ImportManifest and artifact mapping are required")
        return run.result(dry_run)
    if max_bytes is not None and (type(max_bytes) is not int or max_bytes < 0):
        raise ValueError("max_bytes must be a nonnegative integer")
    max_bytes = min(MAX_REPORT_BYTES, max_bytes) if max_bytes is not None else MAX_REPORT_BYTES
    if tool_error is not None:
        run = Run()
        run.fail("validated", "tool_error", "Tool reported failure")
        return dict(run.result(dry_run, snapshotId=manifest.get("snapshotId"), profileId=manifest.get("profileId")), status=422)
    key = manifest.get("runId") or manifest.get("importId")
    digest = manifest_digest(manifest)
    # Invalid JSON values such as arrays must reach manifest validation rather
    # than raising an unhashable-key error before diagnostics can be returned.
    prior = store.get(key) if _text(key) else None
    if prior:
        if prior["manifestDigest"] != digest:
            return dict(state="failed", status=409, complete=False, dryRun=dry_run,
                        existingDigest=prior["manifestDigest"],
                        diagnostics=[dict(stage="received", code="conflict",
                                          message="Same ID with different manifest digest")])
    run = Run()
    for step in (lambda: _validate_files(run, manifest, files, capability, max_bytes, complete),
                 lambda: _parse(run, manifest, files), lambda: _normalize(run),
                 lambda: _check(run, manifest, context, capability)):
        step()
        if run.failed:
            break
    if not run.failed:
        _shape(run, manifest)
        if prior:
            return dict(deepcopy(prior["result"]), replayed=True, dryRun=dry_run)
        run.enter("committed")
    result = run.result(dry_run, manifestDigest=digest, snapshotId=manifest.get("snapshotId"),
                        profileId=manifest.get("profileId"), compileDigest=manifest.get("compileDigest"))
    if not run.failed and not dry_run:
        store[key] = dict(manifestDigest=digest, result=deepcopy(result))
    return result


def judgment(result, context):
    """Evidence from another snapshot/profile is history only; incomplete evidence is unknown."""
    if result.get("dryRun") or result.get("state") not in ("committed", "partial"):
        return "unknown"
    if not all(context.get(k) and result.get(k) for k in ("snapshotId", "profileId")):
        return "unknown"
    if result["snapshotId"] != context["snapshotId"] or result["profileId"] != context["profileId"]:
        return "history"
    if "compileDigest" in context:
        if not context["compileDigest"] or not result.get("compileDigest"):
            return "unknown"
        if result["compileDigest"] != context["compileDigest"]:
            return "history"
    return "current" if result["state"] == "committed" else "unknown"


def detectable_problems():
    """Diagnostic codes for detected problems; tool errors must be supplied explicitly."""
    return dict(foreign_version="unsupported", truncated="truncated", unit_mismatch="unit",
                duplicate_import="replayed/409", tool_error="tool_error")


def import_evidence_run(model, manifest_path, dry_run=False, command_artifact=None):
    """Import a docs/09,19 EvidenceRun manifest through evidence.import_manifest, reporting an HTTP-style status."""
    import evidence
    try:
        result = evidence.import_manifest(model, manifest_path, dry_run, command_artifact=command_artifact)
    except (ValueError, OSError) as error:
        code = "conflict" if "manifest conflicts with existing run" in str(error) else "invalid"
        return dict(status=409 if code == "conflict" else 422, state="failed", complete=False, dryRun=dry_run,
                    diagnostics=[dict(stage="validated", code=code, message=str(error))])
    status = 200 if result["existing"] else 201 if result["written"] else 200
    return dict(result, status=status, complete=True, diagnostics=[])


def import_report_artifact(model, template, artifact):
    """Normalize a registered CSV report; any rejection (e.g. truncated or changed file) is complete=False."""
    try:
        run = eda_report.normalize(model, template, artifact)
    except (ValueError, OSError) as error:
        return dict(status=422, state="failed", complete=False, records=[],
                    diagnostics=[dict(stage="validated", code="invalid", message=str(error))])
    return dict(status=200, state="parsed", complete=True, records=run["edaMeasurements"], diagnostics=[])


CAPABILITY = dict(adapterId="eda-evidence-run", adapterVersion="0.1", toolName="registered-report",
                  supportedToolVersions=[], metrics=[], readOnly=True, artifactKinds=["log", "other"],
                  formatVersions=["ael-eda-csv:1", "sarif:2.1.0"],
                  limitations=["Does not execute external tools", "Tool PASS is not requirement PASS"])
FORBIDDEN_KEYS = ("shell", "command", "env", "environment", "license", "licenseInfo")


def authorize_execution(request, approvals=()):
    """External execution is a separate feature; refuse anything not explicitly approved.

    {"id": ...} requests get a dict decision; {"runnerId": ...} requests raise PermissionError or return the id.
    """
    if isinstance(request, dict) and any(str(key).casefold() in {k.casefold() for k in FORBIDDEN_KEYS} for key in request):
        raise PermissionError("Forbidden execution fields")
    if isinstance(request, dict) and "id" in request and "runnerId" not in request:
        if set(request) != {"id"}:
            raise PermissionError("Unexpected execution fields")
        ok = request["id"] in approvals
        return dict(allowed=ok, reason=None if ok else "external execution not approved")
    if isinstance(request, dict) and set(request) != {"runnerId"}:
        raise PermissionError("Unexpected execution fields")
    if not isinstance(request, dict) or not request.get("runnerId") or request["runnerId"] not in approvals:
        raise PermissionError("External execution requires an explicitly approved runner")
    return request["runnerId"]


IMPORT_STATES = STATES + ("failed", "partial", "unsupported")


def classify(cap, toolVersion, formatVersion):
    """Version-only support check (EDA-D01); unsupported versions are never imported as supported."""
    errors = validate_capability(cap)
    if errors:
        return dict(status="unknown", reasons=errors)
    if isinstance(formatVersion, str) and formatVersion.lower().startswith("fsdb"):
        return dict(status="unsupported", reasons=["FSDB requires canonical SDK/conversion"])
    reasons = [name for name, ok in (("toolVersion", toolVersion in cap["supportedToolVersions"]),
                                     ("formatVersion", formatVersion in cap["formatVersions"])) if not ok]
    return dict(status="unsupported" if reasons else "supported", reasons=reasons)


def run_external(command, approved=False):
    """This adapter never launches tools (EDA-D07); an approved runner is a separate feature."""
    if approved is not True:
        raise PermissionError("External tool execution requires explicit approval")
    raise NotImplementedError("Approved external runner is not implemented")


def summary(model, requirement):
    """Tool/version, scope, acquired vs missing metrics, raw and normalized values, diagnostics.

    toolStatus mirrors tool results only; requirementStatus is never derived from it.
    """
    req = model.records.get(requirement)
    if not req or req["kind"] != "Requirement":
        raise ValueError("Unknown requirement")
    declared = [c for c in req.get("edaConstraints", []) if model.profile in c["profiles"]]
    rows = eda_report.rows(model, requirement)
    metrics, acquired = [], set()
    runs_by_id = {}
    for run in model.by_kind["EvidenceRun"]:
        if run["profileId"] == model.profile:
            runs_by_id.setdefault(run["runId"], run)
    def constraint_key(constraint):
        return json.dumps(constraint, sort_keys=True, separators=(",", ":"))
    for row in rows:
        if row["status"] == "missing":
            continue
        if row["status"] in ("pass", "fail") and row.get("runState") == "current":
            acquired.add(constraint_key(row["constraint"]))
        run = runs_by_id.get(row["runId"], {})
        m = row["measurement"]
        metrics.append(dict(metric=m["metric"], tool=run.get("tool"), scope=m["scope"], corner=m["corner"],
                            original=dict(value=m["value"], unit=m["unit"]), normalized=row.get("value"),
                            normalizedUnit=row.get("unit"), toolStatus=row["status"], runState=row["runState"],
                            sourceLine=m.get("sourceLine"), artifactId=m.get("artifactId")))
    names = {c["metric"] for c in declared}
    missing = {c["metric"] for c in declared if constraint_key(c) not in acquired}
    return dict(requirementId=requirement, capability=CAPABILITY, metrics=metrics,
                acquiredMetrics=sorted(names - missing),
                missingMetrics=sorted(missing),
                diagnostics=eda_report.diagnostic_page(model)["items"],
                requirementStatus="unknown")
