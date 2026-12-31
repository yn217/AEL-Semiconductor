"""docs/94 §8.2/§8.3 migration processing: dry-run, then lock, re-check, backup, stage, convert, validate, publish.

Store layout: ``CURRENT`` (generation pointer), ``generations/<g>/*.json`` (record files shaped
``{"schemaVersion": int, "records": [...]}``) and ``.migration/`` (journals, backups, staging).
Publication is a single atomic replace of the ``CURRENT`` pointer after the new generation directory is
in place; renaming several files one by one is never treated as an atomic switch. Which strategy the
product uses for its real multi-file layout is still open (DEV-001); this module only implements the
journal + generation pointer variant and does not activate any real project.

The pure decision rules for abnormal handling and resume (§8.3) follow the store code; anything the spec does
not determine is returned as 'unknown' and never as a confirmed value.
"""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import stat
import tempfile
from types import CodeType

from model_loader import digest
from project_write_lock import publication_lock

TERMINAL = {"committed", "rolled_back", "failed"}
POINTER = "CURRENT"


class MigrationRefused(Exception):
    """Migration was not started or was stopped before any publication."""


class RecoveryRequired(Exception):
    """An unfinished journal exists; the store must not be opened read-write."""


@dataclass(frozen=True)
class Step:
    source: int
    target: int
    transform: callable          # record -> record
    semantic: callable = None    # record -> JSON value that approvals depend on; None means unprovable
    reversible: bool = False
    version: str = "1"
    validate: callable = None   # optional target-record validator, returns True on success
    target_kind: str = "*"      # * applies to every record
    pre_invariants: tuple = ("record_object", "stable_id")
    post_invariants: tuple = ("record_object", "stable_id", "approval_history_preserved")


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _function_fingerprint(fn):
    if fn is None:
        return None
    code = getattr(fn, "__code__", None)
    if code is None:
        raise MigrationRefused("migration callbacks must have a verifiable version")
    def describe(c):
        return [c.co_code.hex(), list(c.co_names), [describe(x) if isinstance(x, CodeType) else repr(x)
                                                   for x in c.co_consts]]
    closure = [repr(c.cell_contents) for c in (getattr(fn, "__closure__", None) or ())]
    return digest([describe(code), repr(getattr(fn, "__defaults__", None)), closure])


def _step_fingerprint(step):
    return {"source": step.source, "target": step.target, "version": step.version,
            "transform": _function_fingerprint(step.transform), "semantic": _function_fingerprint(step.semantic),
            "validate": _function_fingerprint(step.validate), "reversible": step.reversible,
            "targetKind": step.target_kind, "preInvariants": list(step.pre_invariants),
            "postInvariants": list(step.post_invariants)}


_STEP_INVARIANTS = frozenset({"record_object", "stable_id", "approval_history_preserved"})


def _check_step_record(before, after, invariants):
    if set(invariants) - _STEP_INVARIANTS:
        raise MigrationRefused("unsupported step invariant")
    if "record_object" in invariants and not isinstance(after, dict):
        raise MigrationRefused("record object required")
    if "stable_id" in invariants and (not isinstance(after, dict) or not isinstance(after.get("id"), str)
                                      or not after["id"] or after.get("id") != before.get("id")):
        raise MigrationRefused("record ID changed or missing")
    if "approval_history_preserved" in invariants and "decision" in before and before != after:
        raise MigrationRefused("approval history changed")


def _dump(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode("utf-8")


def _write_atomic(path, data):
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


def init_store(root, files, generation="g0001"):
    """Create a store whose first generation holds ``files`` ({relpath: parsed JSON})."""
    root = Path(root)
    if not isinstance(generation, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", generation):
        raise MigrationRefused("invalid generation name")
    if any(os.path.lexists(root / name) for name in (POINTER, "generations", ".migration")):
        raise MigrationRefused("store already exists")
    prepared, names = [], set()
    for name, value in files.items():
        if not isinstance(name, str):
            raise MigrationRefused("invalid record path")
        path = PurePosixPath(name)
        if (not name or "\\" in name or ":" in name or path.is_absolute() or
                any(not part or part in (".", "..") or part != part.rstrip(" .")
                    for part in name.split("/")) or
                path.suffix != ".json" or any(PureWindowsPath(p).is_reserved() for p in path.parts)):
            raise MigrationRefused("invalid record path")
        folded = name.casefold()
        if folded in names:
            raise MigrationRefused("duplicate record path")
        names.add(folded)
        prepared.append((path, _dump(value)))
    (root / ".migration").mkdir(parents=True, exist_ok=False)
    gen = root / "generations" / generation
    gen.mkdir(parents=True, exist_ok=False)
    for name, data in prepared:
        (gen / name).parent.mkdir(parents=True, exist_ok=True)
        (gen / name).write_bytes(data)
    (root / ".migration").mkdir(parents=True, exist_ok=True)
    _write_atomic(root / POINTER, _dump({"generation": generation}))


def current_generation(root):
    name = json.loads((Path(root) / POINTER).read_text("utf-8"))["generation"]
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise RecoveryRequired("invalid generation pointer")
    return name


def manifest(directory, *, strict=False):
    directory = Path(directory)
    if not directory.is_dir():
        raise MigrationRefused("generation directory is missing")
    result = {}
    pending = [directory]
    while pending:
        parent = pending.pop()
        for path in (parent, *sorted(parent.iterdir())):
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode) or (getattr(info, "st_file_attributes", 0) &
                                               getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)):
                raise MigrationRefused("generation contains a link")
            if path == parent:
                continue
            if stat.S_ISDIR(info.st_mode):
                pending.append(path)
            elif stat.S_ISREG(info.st_mode) and path.suffix == ".json":
                h = hashlib.sha256()
                with path.open("rb") as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        h.update(chunk)
                result[path.relative_to(directory).as_posix()] = h.hexdigest()
            elif strict:
                raise MigrationRefused("generation contains an unsupported file")
    return dict(sorted(result.items()))


def _journals(root):
    folder = Path(root) / ".migration" / "journals"
    return [json.loads(p.read_text("utf-8")) for p in sorted(folder.glob("*.json"))] if folder.is_dir() else []


def _save_journal(root, journal):
    folder = Path(root) / ".migration" / "journals"
    folder.mkdir(parents=True, exist_ok=True)
    _write_atomic(folder / (journal["id"] + ".json"), _dump(journal))


def open_current(root):
    """Directory of the live generation; refuses while an unfinished journal exists."""
    pending = [j["id"] for j in _journals(root) if j["state"] not in TERMINAL]
    if pending:
        raise RecoveryRequired("unfinished migration journal(s): " + ", ".join(pending))
    return Path(root) / "generations" / current_generation(root)


def _convert(data, steps, target, trace=None):
    """Return (converted file value, changed record ids, incompatibility or None)."""
    if (not isinstance(data, dict) or set(data) != {"schemaVersion", "records"}
            or type(data["schemaVersion"]) is not int or not isinstance(data["records"], list)):
        return None, [], "malformed record file"
    version = data["schemaVersion"]
    if type(target) is not int or target < 1 or version < 1:
        return None, [], "invalid schemaVersion"
    if version > target:
        return None, [], f"schemaVersion {version} is newer than target {target}; downgrade is not supported"
    known = {1} | {v for s in steps for v in (s.source, s.target)}
    if version not in known or target not in known:
        return None, [], f"unknown schemaVersion {version} or target {target}"
    chain = []
    if any(type(s.source) is not int or type(s.target) is not int or s.source < 1 or s.target <= s.source or
           not isinstance(s.target_kind, str) or not s.target_kind or
           not isinstance(s.version, str) or not s.version or
           not s.pre_invariants or not s.post_invariants or
           (set(s.pre_invariants) | set(s.post_invariants)) - _STEP_INVARIANTS for s in steps):
        return None, [], "unsupported step metadata or invariant"
    by_source = {s.source: s for s in steps}
    if len(by_source) != len(steps):
        return None, [], "ambiguous migration steps"
    while version < target:
        step = by_source.get(version)
        if step is None or step.target <= version or step.target > target:
            return None, [], f"no migration step from schemaVersion {version} toward {target}"
        chain.append(step)
        version = step.target
    records, changed = data["records"], set()
    try:
        for step in chain:
            input_hash = digest(records)
            transformed = []
            for record in records:
                if not isinstance(record, dict):
                    return None, [], "record object required"
                if step.target_kind != "*" and record.get("kind") != step.target_kind:
                    transformed.append(record)
                    continue
                _check_step_record(record, record, step.pre_invariants)
                changed_record = step.transform(json.loads(json.dumps(record)))
                _check_step_record(record, changed_record, step.post_invariants)
                if step.validate is not None and step.validate(changed_record) is not True:
                    return None, [], f"target validation failed for schemaVersion {step.target}"
                transformed.append(changed_record)
            records = transformed
            if trace is not None:
                trace.append(dict(source=step.source, target=step.target, version=step.version,
                                  inputHash=input_hash, outputHash=digest(records)))
    except MigrationRefused as exc:
        return None, [], str(exc)
    except Exception as exc:
        return None, [], f"transform failed: {type(exc).__name__}"
    for before, after in zip(data["records"], records):
        if before != after:
            changed.add(before.get("id") if isinstance(before, dict) else None)
    return {"schemaVersion": target, "records": records}, sorted(map(str, changed)), None


def plan(root, steps, target, *, reference_fields=("target", "refs"), expected_context=None):
    """Dry-run: reads only, writes nothing. Incompatibilities are reported, never repaired."""
    steps = list(steps)
    root = Path(root)
    gen = open_current(root)
    source = manifest(gen, strict=True)
    files, incompatible, diagnostics, total_new = {}, [], [], 0
    converted_all, source_files, review_required, conversion_trace = {}, {}, [], {}
    for name in source:
        try:
            data = json.loads((gen / name).read_text("utf-8"))
        except (ValueError, UnicodeDecodeError):
            data = None
        trace = []
        converted, changed, problem = _convert(data, steps, target, trace)
        if problem:
            incompatible.append({"file": name, "reason": problem})
            continue
        converted_all[name] = converted
        conversion_trace[name] = trace
        source_files[name] = data
        total_new += len(_dump(converted))
        files[name] = {"fromVersion": data["schemaVersion"], "records": len(data["records"]),
                       "changedRecordIds": changed}
    if not incompatible:
        try:
            _check_target(converted_all, gen, source_files, reference_fields)
            if expected_context is not None:
                check_store_context(source_files, expected_context)
                check_store_context(converted_all, expected_context)
            review_required = _semantic_changes(source_files, converted_all, steps)
        except (MigrationRefused, KeyError, TypeError) as exc:
            incompatible.append({"file": None, "reason": str(exc)})
    old_bytes = sum((gen / n).stat().st_size for n in source)
    needed = old_bytes + total_new  # backup copy + staged generation
    free = shutil.disk_usage(root).free
    if needed > free:
        incompatible.append({"file": None, "reason": f"insufficient space: need {needed}, free {free}"})
    pending = all(f["fromVersion"] == target for f in files.values()) and not incompatible
    body = {"sourceGeneration": gen.name, "sourceManifestDigest": digest(source), "targetVersion": target,
            "files": files, "affectedRecords": sum(len(f["changedRecordIds"]) for f in files.values()),
            "estimatedBytes": needed,
            "stepVersions": [[s.source, s.target] for s in steps],
            "stepFingerprints": [_step_fingerprint(s) for s in steps],
            "conversionTrace": conversion_trace,
            "referenceFields": list(reference_fields), "expectedContext": expected_context,
            "reviewRequired": review_required,
            "targetManifestDigest": digest({n: _sha(_dump(v)) for n, v in converted_all.items()}),
            "compatibility": "incompatible" if incompatible else ("noop" if pending else "compatible"),
            "incompatibilities": incompatible, "diagnostics": diagnostics}
    body["planDigest"] = digest(body)
    return body


def describe_plan(execution_plan, *, plan_id, source_versions, target_versions, compatibility="unknown"):
    """Project a dry-run into the separate docs/94 candidate contract.

    Version axes and compatibility classification must be supplied explicitly.
    This is a review document; the execution plan digest remains the execution token.
    """
    from model_loader import validate_migration_candidate

    files = execution_plan.get("files", {})
    if not files or any(f["fromVersion"] != source_versions.get("recordSchemaVersion") for f in files.values()):
        raise MigrationRefused("record source version does not match the dry-run")
    if target_versions.get("recordSchemaVersion") != execution_plan.get("targetVersion"):
        raise MigrationRefused("record target version does not match the dry-run")
    if execution_plan.get("compatibility") == "incompatible":
        compatibility = "unknown"
    diagnostics = [str(x.get("reason", "incompatible")) for x in execution_plan.get("incompatibilities", [])]
    other_axes = set(source_versions) - {"recordSchemaVersion"}
    if any(source_versions[k] != target_versions.get(k) for k in other_axes):
        compatibility = "unknown"
        diagnostics.append("non-record version changes require separate migration evidence")
    steps = [dict(id=f"step-{i + 1}", transformVersion=s["version"], targetKind=s["targetKind"],
                  preInvariants=s["preInvariants"], postInvariants=s["postInvariants"], reversible=s["reversible"])
             for i, s in enumerate(execution_plan["stepFingerprints"])]
    candidate = dict(type="MigrationPlan", id=plan_id, sourceVersions=source_versions, targetVersions=target_versions,
                     sourceManifestDigest=execution_plan["sourceManifestDigest"], steps=steps,
                     affectedRecords=execution_plan["affectedRecords"], estimatedBytes=execution_plan["estimatedBytes"],
                     compatibility=compatibility, diagnostics=diagnostics)
    validate_migration_candidate(candidate)
    return candidate


def describe_journal(journal, candidate_plan):
    """Project recorded execution evidence into the candidate journal contract.

    A journal without recorded backup/staging locations cannot be represented
    by this candidate schema and is refused.
    """
    from model_loader import validate_migration_candidate

    if not isinstance(candidate_plan, dict) or candidate_plan.get("type") != "MigrationPlan":
        raise MigrationRefused("migration plan candidate required")
    validate_migration_candidate(candidate_plan)
    fingerprints = journal.get("stepFingerprints", [])
    expected = [dict(id=f"step-{i + 1}", transformVersion=s["version"], targetKind=s["targetKind"],
                     preInvariants=s["preInvariants"], postInvariants=s["postInvariants"], reversible=s["reversible"])
                for i, s in enumerate(fingerprints)]
    if (candidate_plan["sourceManifestDigest"] != journal.get("preDigest") or
            candidate_plan["targetVersions"]["recordSchemaVersion"] != journal.get("targetVersion") or
            candidate_plan["steps"] != expected or not journal.get("stagingRoot") or not journal.get("backupRef")):
        raise MigrationRefused("journal does not match the candidate plan or lacks recorded locations")
    staged = any(s.get("id") == "staged" for s in journal.get("completedSteps", []))
    trace = journal.get("conversionTrace", {})
    if staged and (not trace or digest(trace) != journal.get("conversionTraceDigest")):
        raise MigrationRefused("conversion evidence is unavailable or changed")
    completed = { (e["source"], e["target"], e["version"]) for entries in trace.values() for e in entries } if staged else set()
    result = dict(type="MigrationJournal", id=journal["id"], planDigest=digest(candidate_plan), state=journal["state"],
                  completedSteps=[f"step-{i + 1}" for i, s in enumerate(fingerprints)
                                  if (s["source"], s["target"], s["version"]) in completed],
                  stagingRoot=journal["stagingRoot"], backupRef=journal["backupRef"], preDigest=journal["preDigest"])
    if journal.get("postDigest"):
        result["postDigest"] = journal["postDigest"]
    validate_migration_candidate(result, candidate_plan)
    return result


def check_store_context(files, expected):
    """Check the caller's snapshot/profile scope without inferring missing identifiers."""
    if not isinstance(expected, dict) or set(expected) != {"snapshotId", "profileId"} or not all(
            isinstance(v, str) and v for v in expected.values()):
        raise MigrationRefused("snapshotId and profileId required")
    for name, data in files.items():
        for record in data["records"]:
            if any(record.get(k) != v for k, v in expected.items()):
                raise MigrationRefused(f"{name}: snapshot/profile mismatch for {record.get('id')}")


def _check_target(staged, gen, source_files, reference_fields):
    ids = {}
    for name, data in staged.items():
        for record in data["records"]:
            rid = record.get("id") if isinstance(record, dict) else None
            if not isinstance(rid, str) or rid in ids:
                raise MigrationRefused(f"{name}: missing or duplicate record id {rid!r}")
            ids[rid] = record
    old_ids = {r["id"] for d in source_files.values() for r in d["records"]}
    if old_ids != set(ids):
        raise MigrationRefused("record ID set changed: " + ", ".join(sorted(old_ids ^ set(ids))[:5]))
    for name, data in staged.items():
        for record in data["records"]:
            for field in reference_fields:
                value = record.get(field)
                for ref in ([] if value is None else value if isinstance(value, list) else [value]):
                    if ref not in ids:
                        raise MigrationRefused(f"{name}: {record['id']}.{field} references missing {ref!r}")
    for data in source_files.values():
        for record in data["records"]:
            if "decision" in record:  # approval history must survive byte-for-byte
                new = ids[record["id"]]
                if new != record:
                    raise MigrationRefused(f"approval history changed for {record['id']}")


def _semantic_changes(source_files, staged, steps):
    """Approvals whose target meaning changed or cannot be proven unchanged."""
    semantics = [s.semantic for s in steps]
    old = {r["id"]: r for d in source_files.values() for r in d["records"]}
    new = {r["id"]: r for d in staged.values() for r in d["records"]}
    required = []
    for rid, record in sorted(old.items()):
        if record.get("decision") != "approved":
            continue
        target = record.get("target")
        if target not in old or target not in new:
            required.append({"approvalId": rid, "target": target, "reason": "unknown"})
            continue
        if old[target] == new.get(target):
            continue
        try:
            pairs = [(f(old[target]), f(new[target])) for f in semantics if f is not None]
            if not semantics or not all(semantics) or any(a is None or b is None for a, b in pairs):
                reason = "unknown"
            elif all(a == b for a, b in pairs):
                continue
            else:
                reason = "changed"
        except Exception:
            reason = "unknown"
        required.append({"approvalId": rid, "target": target, "reason": reason})
    return required


def migrate(root, plan_digest, steps, target, *, confirmed_by, reference_fields=("target", "refs"),
            expected_context=None, fault=None):
    """Run a confirmed plan. ``fault(point)`` is a test hook that may raise to simulate a stop."""
    root = Path(root)
    steps = list(steps)
    fault = fault or (lambda point: None)
    if not confirmed_by:
        raise MigrationRefused("explicit human confirmation is required")
    for journal in _journals(root):
        if journal["planDigest"] == plan_digest and journal["state"] == "committed":
            if (journal.get("stepFingerprints") != [_step_fingerprint(s) for s in steps] or
                    journal.get("targetVersion") != target or journal.get("referenceFields") != list(reference_fields)
                    or journal.get("expectedContext") != expected_context):
                raise MigrationRefused("committed plan steps or target differ")
            _verify_publication(root, journal, published=True)
            return journal  # same plan re-run: nothing duplicated
    with publication_lock(root):
        open_current(root)
        current = plan(root, steps, target, reference_fields=reference_fields, expected_context=expected_context)
        if current["compatibility"] != "compatible":
            raise MigrationRefused(f"plan is {current['compatibility']}: {current['incompatibilities']}")
        if current["planDigest"] != plan_digest:
            raise MigrationRefused("current digest differs from the confirmed plan; run dry-run again")
        gen = root / "generations" / current["sourceGeneration"]
        number = len(list((root / "generations").iterdir())) + 1
        new_name = f"g{number:04d}"
        while (root / "generations" / new_name).exists():
            number += 1
            new_name = f"g{number:04d}"
        mig = root / ".migration"
        base_id = "mig-" + plan_digest[:16]
        used_ids = {j["id"] for j in _journals(root)}
        journal_id, attempt = base_id, 1
        while journal_id in used_ids:
            attempt += 1
            journal_id = f"{base_id}-a{attempt}"
        journal = {"id": journal_id, "planDigest": plan_digest, "state": "planned",
                   "confirmedBy": confirmed_by, "completedSteps": [], "preDigest": current["sourceManifestDigest"],
                   "sourceGeneration": gen.name, "stepFingerprints": current["stepFingerprints"], "targetVersion": target,
                   "referenceFields": list(reference_fields), "expectedContext": expected_context,
                   "backupRef": None, "stagingRoot": None, "newGeneration": new_name, "reviewRequired": []}
        stage = mig / "staging" / journal["id"]
        if stage.exists():
            raise MigrationRefused("stage already exists for this plan; it is not reused unverified")
        _save_journal(root, journal)

        def mark(state=None, step=None, step_input=None, step_output=None, **extra):
            if state:
                journal["state"] = state
            if step:
                input_hash = step_input or journal["preDigest"]
                output_hash = step_output or extra.get("postDigest", input_hash)
                journal["completedSteps"].append({"id": step, "inputHash": input_hash, "outputHash": output_hash})
            journal.update(extra)
            _save_journal(root, journal)

        try:
            fault("lock")
            source = manifest(gen, strict=True)
            source_files = {n: json.loads((gen / n).read_text("utf-8")) for n in source}
            backup = mig / "backups" / journal["id"]
            shutil.copytree(gen, backup)
            if manifest(backup, strict=True) != source:
                raise MigrationRefused("backup verification failed")
            mark(step="backup-verified", backupRef=str(backup.relative_to(root)))
            fault("backup")
            stage.mkdir(parents=True)
            if stage.stat().st_dev != (root / "generations").stat().st_dev:
                raise MigrationRefused("staging is not on the same filesystem as generations")
            staged, conversion_trace = {}, {}
            for name in source:
                conversion_trace[name] = []
                staged[name], _, problem = _convert(source_files[name], steps, target, conversion_trace[name])
                if problem:
                    raise MigrationRefused(problem)
            if conversion_trace != current["conversionTrace"]:
                raise MigrationRefused("conversion step hashes differ from confirmed dry-run")
            journal["conversionTrace"] = conversion_trace
            journal["conversionTraceDigest"] = digest(conversion_trace)
            if digest({n: _sha(_dump(v)) for n, v in staged.items()}) != current["targetManifestDigest"]:
                raise MigrationRefused("conversion differs from confirmed dry-run")
            for name, data in staged.items():
                (stage / name).parent.mkdir(parents=True, exist_ok=True)
                (stage / name).write_bytes(_dump(data))
            stage_digest = digest(manifest(stage, strict=True))
            mark("staged", "staged", step_output=stage_digest, stagingRoot=str(stage.relative_to(root)))
            fault("staged")
            _check_target(staged, gen, source_files, reference_fields)
            reread = {n: json.loads((stage / n).read_text("utf-8")) for n in staged}
            if reread != staged:
                raise MigrationRefused("staged files differ from converted data")
            required = _semantic_changes(source_files, staged, steps)
            if required != current["reviewRequired"]:
                raise MigrationRefused("approval meaning differs from confirmed dry-run")
            if required:
                notice = {"schemaVersion": target, "records": [
                    {"id": "re-review-" + r["approvalId"], "kind": "reReviewRequired", **r} for r in required]}
                notice_name = "migration-review-required.json"
                if (stage / notice_name).exists():
                    notice_name = f"migration-review-required-{journal['id']}.json"
                if (stage / notice_name).exists():
                    raise MigrationRefused("migration review notice would overwrite source data")
                (stage / notice_name).write_bytes(_dump(notice))
                journal["reviewNotice"] = notice_name
            mark("validated", "validated", step_input=stage_digest, postDigest=digest(manifest(stage, strict=True)), reviewRequired=required)
            fault("validated")
            mark("publishing")
            if manifest(gen, strict=True) != source or current_generation(root) != gen.name:
                raise MigrationRefused("source changed before publication")
            os.rename(stage, root / "generations" / new_name)
            fault("renamed")
            _write_atomic(root / POINTER, _dump({"generation": new_name}))
            mark("committed", "published", step_input=journal["postDigest"], step_output=journal["postDigest"])
        except BaseException as exc:
            if current_generation(root) == new_name:  # pointer already switched; cannot be undone here
                mark("committed", "published", step_input=journal["postDigest"], step_output=journal["postDigest"])
                raise
            _abandon(root, journal, stage, new_name, "failed" if isinstance(exc, Exception) else "rolled_back",
                     repr(exc))
            raise
        return journal


def rebuild_derived_index(canonical_dir, destination, build, validate):
    """Rebuild only a derived file. Keep the previous index until validation succeeds."""
    canonical = Path(canonical_dir).resolve()
    destination = Path(destination).resolve()
    if destination == canonical or canonical in destination.parents or destination.suffix.lower() not in (".db", ".sqlite", ".sqlite3"):
        raise MigrationRefused("derived index must be outside the canonical generation")
    before = manifest(canonical)
    try:
        source = {name: json.loads((canonical / name).read_text("utf8")) for name in before}
        if not source or any(type(d.get("schemaVersion")) is not int or d["schemaVersion"] < 1 or
                             not isinstance(d.get("records"), list) for d in source.values()):
            raise ValueError("invalid canonical structure")
        _check_target(source, canonical, source, ("target", "refs"))
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise MigrationRefused("canonical data invalid; index rebuild refused") from exc
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".reindex-", suffix=".tmp", dir=destination.parent)
    os.close(fd)
    stage = Path(name)
    try:
        build(canonical, stage)
        if validate(stage) is not True:
            raise MigrationRefused("derived index validation failed")
        if manifest(canonical) != before:
            raise MigrationRefused("canonical generation changed during reindex")
        os.replace(stage, destination)
        return {"state": "committed", "canonicalDigest": digest(before), "indexDigest": _sha(destination.read_bytes())}
    finally:
        stage.unlink(missing_ok=True)


def _abandon(root, journal, stage, new_name, state, reason):
    for leftover in (stage, root / "generations" / new_name):
        if leftover.exists():
            target = root / ".migration" / "quarantine" / (journal["id"] + "-" + leftover.parent.name)
            target.parent.mkdir(parents=True, exist_ok=True)
            os.rename(leftover, target)
    journal.update(state=state, lastDiagnostic=reason)
    _save_journal(root, journal)


def _verify_publication(root, journal, *, published):
    """Verify recorded step hashes against preserved files before replay or recovery."""
    jid, generation = journal.get("id"), journal.get("newGeneration")
    if not all(isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_-]+", v) for v in (jid, generation)):
        raise RecoveryRequired("invalid journal identity or generation")
    backup = root / ".migration" / "backups" / jid
    target = root / "generations" / generation
    if not backup.is_dir() or not target.is_dir():
        raise RecoveryRequired("migration backup or target generation missing")
    pre = digest(manifest(backup, strict=True))
    target_manifest = manifest(target, strict=True)
    post = digest(target_manifest)
    if pre != journal.get("preDigest") or post != journal.get("postDigest"):
        raise RecoveryRequired("migration generation digest mismatch")
    if "conversionTrace" in journal:
        trace = journal["conversionTrace"]
        if not isinstance(trace, dict) or digest(trace) != journal.get("conversionTraceDigest"):
            raise RecoveryRequired("migration conversion trace digest mismatch")
        if set(trace) != set(manifest(backup, strict=True)):
            raise RecoveryRequired("migration conversion trace files differ")
        try:
            for name, entries in trace.items():
                old = json.loads((backup / name).read_text("utf-8"))
                new = json.loads((target / name).read_text("utf-8"))
                current_hash, version = digest(old["records"]), old["schemaVersion"]
                for entry in entries:
                    step = next(s for s in journal["stepFingerprints"] if s["source"] == version)
                    if (entry["source"], entry["target"], entry["version"], entry["inputHash"]) != (
                            version, step["target"], step["version"], current_hash):
                        raise RecoveryRequired("migration conversion step evidence differs")
                    current_hash, version = entry["outputHash"], entry["target"]
                if current_hash != digest(new["records"]) or version != new["schemaVersion"]:
                    raise RecoveryRequired("migration conversion output differs")
        except (KeyError, TypeError, ValueError, OSError, StopIteration) as exc:
            raise RecoveryRequired("invalid migration conversion trace") from exc
    if journal.get("reviewRequired"):
        notice_name = journal.get("reviewNotice", "migration-review-required.json")
        if notice_name not in target_manifest:
            raise RecoveryRequired("migration review notice missing")
        target_manifest.pop(notice_name)
    staged = digest(target_manifest)
    expected = [dict(id="backup-verified", inputHash=pre, outputHash=pre),
                dict(id="staged", inputHash=pre, outputHash=staged),
                dict(id="validated", inputHash=staged, outputHash=post)]
    if published:
        expected.append(dict(id="published", inputHash=post, outputHash=post))
    if journal.get("completedSteps") != expected:
        raise RecoveryRequired("migration completed step hashes differ")


def recover_store(root):
    """Settle journals left unfinished by a crash. The old generation stays live unless the pointer moved."""
    root = Path(root)
    with publication_lock(root):
        settled = []
        for journal in _journals(root):
            if journal.get("state") not in STATES:
                raise RecoveryRequired("unknown migration journal state")
            if journal["state"] in TERMINAL:
                continue
            new_name = journal["newGeneration"]
            if (not isinstance(new_name, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", new_name) or
                    not re.fullmatch(r"[A-Za-z0-9_-]+", journal.get("id", ""))):
                raise RecoveryRequired("invalid journal generation")
            live = current_generation(root)
            live_digest = digest(manifest(root / "generations" / live, strict=True))
            if live == new_name:
                if journal["state"] != "publishing" or not journal.get("postDigest") or live_digest != journal["postDigest"]:
                    raise RecoveryRequired("published generation does not match validated journal")
                _verify_publication(root, journal, published=False)
                journal["completedSteps"].append(dict(id="published", inputHash=live_digest, outputHash=live_digest))
                journal.update(state="committed")
                _save_journal(root, journal)
            else:
                if live != journal.get("sourceGeneration") or not journal.get("preDigest") or live_digest != journal["preDigest"]:
                    raise RecoveryRequired("live generation does not match journal preDigest")
                if (root / "generations" / new_name).exists():
                    if journal["state"] != "publishing":
                        raise RecoveryRequired("unexpected target generation exists")
                    _verify_publication(root, journal, published=False)
                stage = root / ".migration" / "staging" / journal["id"]
                _abandon(root, journal, stage, new_name, "rolled_back", "recovered after interruption")
            settled.append((journal["id"], journal["state"]))
        return settled


STATES = ('planned', 'staged', 'validated', 'publishing', 'committed', 'rolled_back', 'failed')
TERMINAL_STATES = frozenset({'committed', 'rolled_back', 'failed'})
UNFINISHED_STATES = frozenset(STATES) - TERMINAL_STATES
_FORWARD = {'planned': 'staged', 'staged': 'validated', 'validated': 'publishing', 'publishing': 'committed'}

# Candidates only; distinct from the existing commands of docs/20.
ADDITIONAL_CANDIDATE_COMMANDS = frozenset({'migrate --dry-run'})


@dataclass(frozen=True)
class Decision:
    action: str
    read_write: bool
    reason: str


def can_transition(old, new):
    if old not in STATES or new not in STATES:
        raise ValueError('Unknown state')
    if old in TERMINAL_STATES:
        return False
    if new == 'failed':
        return True
    if new == 'rolled_back':
        return old != 'planned'
    return _FORWARD.get(old) == new


def decide_recovery(journal, current_digest):
    """Startup decision for one journal given the observed live generation digest.

    journal: dict with state, preDigest, postDigest (optional).
    Never opens a half-published version read-write.
    """
    state = journal.get('state')
    pre, post = journal.get('preDigest'), journal.get('postDigest')
    if state not in STATES:
        return Decision('unknown', False, 'unknown journal state')
    if state == 'committed':
        if post is not None and current_digest == post:
            return Decision('none', True, 'committed generation is live')
        return Decision('unknown', False, 'committed journal does not match live generation')
    if state in ('rolled_back', 'failed', 'planned', 'staged', 'validated'):
        if pre is not None and current_digest == pre:
            action = 'none' if state in TERMINAL_STATES else 'keep_old_generation'
            return Decision(action, True, 'previous generation is live')
        return Decision('unknown', False, 'live generation does not match preDigest')
    if pre is not None and current_digest == pre:
        return Decision('keep_old_generation', True, 'switch not applied; previous generation kept')
    if post is not None and current_digest == post:
        return Decision('restore_validated_generation', False, 'validated generation is live; finish journal before read-write')
    return Decision('unknown', False, 'mixed or unidentified generation; read-write refused')


def check_resume(journal, plan_digest, steps):
    """Compare a re-run against the journal; steps: [{id, inputHash, outputHash}].

    Every step in journal['completedSteps'] must match on id and both hashes.
    """
    if not isinstance(plan_digest, str) or not plan_digest or journal.get('planDigest') != plan_digest:
        return Decision('refuse', False, 'planDigest mismatch')
    if (not isinstance(steps, (list, tuple)) or any(not isinstance(s, dict) or
            not isinstance(s.get('id'), str) or not s['id'] for s in steps)
            or len({s['id'] for s in steps}) != len(steps)):
        return Decision('refuse', False, 'invalid or duplicate plan steps')
    completed = journal.get('completedSteps', [])
    if not isinstance(completed, (list, tuple)) or len(completed) > len(steps):
        return Decision('refuse', False, 'invalid completed steps')
    for done, step in zip(completed, steps):
        if not isinstance(done, dict) or done.get('id') != step['id']:
            return Decision('refuse', False, 'completed steps are not a plan prefix')
        for key in ('inputHash', 'outputHash'):
            if not isinstance(done.get(key), str) or not done[key] or done[key] != step.get(key):
                return Decision('refuse', False, '%s mismatch: %s' % (key, done.get('id')))
    return Decision('resume', False, 'hashes match')


def check_downgrade(current_version, target_version):
    """Schema versions are integers (currently 1); forced downgrade is never allowed."""
    for value in (current_version, target_version):
        if type(value) is not int or value < 1:
            return Decision('unknown', False, 'invalid schemaVersion')
    if target_version < current_version:
        return Decision('refuse', False, 'downgrade is not allowed')
    return Decision('allow', False, 'not a downgrade')


def derived_failure_action(canonical_changed, derived_ok):
    """A derived-DB-only failure keeps canonical data and triggers re-index."""
    if derived_ok:
        return Decision('none', True, 'derived index updated')
    if canonical_changed:
        return Decision('unknown', False, 'canonical changed with derived failure; use journal recovery')
    return Decision('reindex', True, 'canonical unchanged; rebuild derived index')


def classify_command(name):
    if name in ADDITIONAL_CANDIDATE_COMMANDS:
        return 'additional_candidate'
    return 'unknown'


def recover(target, current_digest=None):
    """recover(root) settles unfinished journals in a store; recover(journal, digest) is the pure startup decision."""
    if current_digest is None and not isinstance(target, dict):
        return recover_store(target)
    return decide_recovery(target, current_digest)
