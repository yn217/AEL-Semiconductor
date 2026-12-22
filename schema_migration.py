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
from pathlib import Path
import shutil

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


def _sha(data):
    return hashlib.sha256(data).hexdigest()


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
    gen = root / "generations" / generation
    for name, value in files.items():
        (gen / name).parent.mkdir(parents=True, exist_ok=True)
        (gen / name).write_bytes(_dump(value))
    (root / ".migration").mkdir(parents=True, exist_ok=True)
    _write_atomic(root / POINTER, _dump({"generation": generation}))


def current_generation(root):
    return json.loads((Path(root) / POINTER).read_text("utf-8"))["generation"]


def manifest(directory):
    directory = Path(directory)
    return {p.relative_to(directory).as_posix(): _sha(p.read_bytes())
            for p in sorted(directory.rglob("*.json")) if p.is_file()}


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


def _convert(data, steps, target):
    """Return (converted file value, changed record ids, incompatibility or None)."""
    if (not isinstance(data, dict) or set(data) != {"schemaVersion", "records"}
            or type(data["schemaVersion"]) is not int or not isinstance(data["records"], list)):
        return None, [], "malformed record file"
    version = data["schemaVersion"]
    if version > target:
        return None, [], f"schemaVersion {version} is newer than target {target}; downgrade is not supported"
    chain = []
    by_source = {s.source: s for s in steps}
    while version < target:
        step = by_source.get(version)
        if step is None or step.target <= version or step.target > target:
            return None, [], f"no migration step from schemaVersion {version} toward {target}"
        chain.append(step)
        version = step.target
    records, changed = data["records"], set()
    for step in chain:
        records = [step.transform(json.loads(json.dumps(r))) for r in records]
    for before, after in zip(data["records"], records):
        if before != after:
            changed.add(before.get("id") if isinstance(before, dict) else None)
    return {"schemaVersion": target, "records": records}, sorted(map(str, changed)), None


def plan(root, steps, target):
    """Dry-run: reads only, writes nothing. Incompatibilities are reported, never repaired."""
    root = Path(root)
    gen = open_current(root)
    source = manifest(gen)
    files, incompatible, diagnostics, total_new = {}, [], [], 0
    converted_all = {}
    for name in source:
        try:
            data = json.loads((gen / name).read_text("utf-8"))
        except (ValueError, UnicodeDecodeError):
            data = None
        converted, changed, problem = _convert(data, steps, target)
        if problem:
            incompatible.append({"file": name, "reason": problem})
            continue
        converted_all[name] = converted
        total_new += len(_dump(converted))
        files[name] = {"fromVersion": data["schemaVersion"], "records": len(data["records"]),
                       "changedRecordIds": changed}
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
            "compatibility": "incompatible" if incompatible else ("noop" if pending else "compatible"),
            "incompatibilities": incompatible, "diagnostics": diagnostics}
    body["planDigest"] = digest(body)
    return body


def _check_target(staged, gen, source_files, reference_fields):
    ids = {}
    for name, data in staged.items():
        for record in data["records"]:
            rid = record.get("id") if isinstance(record, dict) else None
            if not isinstance(rid, str) or rid in ids:
                raise MigrationRefused(f"{name}: missing or duplicate record id {rid!r}")
            ids[rid] = name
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
                new = next(r for d in staged.values() for r in d["records"] if r["id"] == record["id"])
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
        if target not in old or old[target] == new.get(target):
            continue
        if all(semantics) and all(f(old[target]) == f(new[target]) for f in semantics):
            continue
        reason = "unknown" if not all(semantics) else "changed"
        required.append({"approvalId": rid, "target": target, "reason": reason})
    return required


def migrate(root, plan_digest, steps, target, *, confirmed_by, reference_fields=("target", "refs"), fault=None):
    """Run a confirmed plan. ``fault(point)`` is a test hook that may raise to simulate a stop."""
    root = Path(root)
    fault = fault or (lambda point: None)
    if not confirmed_by:
        raise MigrationRefused("explicit human confirmation is required")
    for journal in _journals(root):
        if journal["planDigest"] == plan_digest and journal["state"] == "committed":
            return journal  # same plan re-run: nothing duplicated
    with publication_lock(root):
        open_current(root)
        current = plan(root, steps, target)
        if current["compatibility"] != "compatible":
            raise MigrationRefused(f"plan is {current['compatibility']}: {current['incompatibilities']}")
        if current["planDigest"] != plan_digest:
            raise MigrationRefused("current digest differs from the confirmed plan; run dry-run again")
        gen = root / "generations" / current["sourceGeneration"]
        number = len(list((root / "generations").iterdir())) + 1
        new_name = f"g{number:04d}"
        mig = root / ".migration"
        journal = {"id": "mig-" + plan_digest[:16], "planDigest": plan_digest, "state": "planned",
                   "confirmedBy": confirmed_by, "completedSteps": [], "preDigest": current["sourceManifestDigest"],
                   "backupRef": None, "stagingRoot": None, "newGeneration": new_name, "reviewRequired": []}
        stage = mig / "staging" / journal["id"]
        if stage.exists():
            raise MigrationRefused("stage already exists for this plan; it is not reused unverified")
        _save_journal(root, journal)

        def mark(state=None, step=None, **extra):
            if state:
                journal["state"] = state
            if step:
                journal["completedSteps"].append(step)
            journal.update(extra)
            _save_journal(root, journal)

        try:
            fault("lock")
            source = manifest(gen)
            source_files = {n: json.loads((gen / n).read_text("utf-8")) for n in source}
            backup = mig / "backups" / journal["id"]
            shutil.copytree(gen, backup)
            if manifest(backup) != source:
                raise MigrationRefused("backup verification failed")
            mark(step="backup-verified", backupRef=str(backup.relative_to(root)))
            fault("backup")
            stage.mkdir(parents=True)
            if stage.stat().st_dev != (root / "generations").stat().st_dev:
                raise MigrationRefused("staging is not on the same filesystem as generations")
            staged = {}
            for name in source:
                staged[name], _, problem = _convert(source_files[name], steps, target)
                if problem:
                    raise MigrationRefused(problem)
            for name, data in staged.items():
                (stage / name).parent.mkdir(parents=True, exist_ok=True)
                (stage / name).write_bytes(_dump(data))
            mark("staged", "staged", stagingRoot=str(stage.relative_to(root)))
            fault("staged")
            _check_target(staged, gen, source_files, reference_fields)
            reread = {n: json.loads((stage / n).read_text("utf-8")) for n in staged}
            if reread != staged:
                raise MigrationRefused("staged files differ from converted data")
            required = _semantic_changes(source_files, staged, steps)
            if required:
                notice = {"schemaVersion": target, "records": [
                    {"id": "re-review-" + r["approvalId"], "kind": "reReviewRequired", **r} for r in required]}
                (stage / "migration-review-required.json").write_bytes(_dump(notice))
            mark("validated", "validated", postDigest=digest(manifest(stage)), reviewRequired=required)
            fault("validated")
            mark("publishing")
            if manifest(gen) != source or current_generation(root) != gen.name:
                raise MigrationRefused("source changed before publication")
            os.rename(stage, root / "generations" / new_name)
            fault("renamed")
            _write_atomic(root / POINTER, _dump({"generation": new_name}))
            mark("committed", "published")
        except BaseException as exc:
            if current_generation(root) == new_name:  # pointer already switched; cannot be undone here
                mark("committed", "published-after-error")
                raise
            _abandon(root, journal, stage, new_name, "failed" if isinstance(exc, Exception) else "rolled_back",
                     repr(exc))
            raise
        return journal


def _abandon(root, journal, stage, new_name, state, reason):
    for leftover in (stage, root / "generations" / new_name):
        if leftover.exists():
            target = root / ".migration" / "quarantine" / (journal["id"] + "-" + leftover.parent.name)
            target.parent.mkdir(parents=True, exist_ok=True)
            os.rename(leftover, target)
    journal.update(state=state, lastDiagnostic=reason)
    _save_journal(root, journal)


def recover_store(root):
    """Settle journals left unfinished by a crash. The old generation stays live unless the pointer moved."""
    root = Path(root)
    with publication_lock(root):
        settled = []
        for journal in _journals(root):
            if journal["state"] in TERMINAL:
                continue
            new_name = journal["newGeneration"]
            if current_generation(root) == new_name:
                journal.update(state="committed")
                _save_journal(root, journal)
            else:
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
    if journal.get('planDigest') != plan_digest:
        return Decision('refuse', False, 'planDigest mismatch')
    by_id = {step.get('id'): step for step in steps}
    for done in journal.get('completedSteps', ()):
        step = by_id.get(done.get('id'))
        if step is None:
            return Decision('refuse', False, 'completed step missing from plan: %s' % done.get('id'))
        for key in ('inputHash', 'outputHash'):
            if done.get(key) is None or done.get(key) != step.get(key):
                return Decision('refuse', False, '%s mismatch: %s' % (key, done.get('id')))
    return Decision('resume', False, 'hashes match')


def check_downgrade(current_version, target_version):
    """Schema versions are integers (currently 1); forced downgrade is never allowed."""
    for value in (current_version, target_version):
        if type(value) is not int:
            return Decision('unknown', False, 'non-integer schemaVersion')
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
