"""Check and publish immutable v1 evidence manifests, without running commands.

Input hashes use model_loader.digest of the selected profile or ID -> value
maps. Trace records include anchors. Log files are outputs, never run inputs.
Commands are never executed by the importer. An optional registered command
artifact can be checked against the recorded digest.
"""
import hashlib
import json
import os
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

import model_loader as loader
from source_index import Changed, ValidationReader


def input_digests(model):
    groups = dict(specDigest={}, rtlDigest={}, testDigest={}, traceDigest={})
    for rid, record in model.records.items():
        scope = loader.profiles(record)
        if scope and model.profile not in scope:
            continue
        kind = record["kind"]
        if kind == "Artifact":
            art = record["artifactKind"]
            if art not in {"rtl", "spec", "test", "uvm", "sva", "checker"}:
                continue
            group = {"rtl": "rtlDigest", "spec": "specDigest"}.get(art, "testDigest")
            groups[group][rid] = model.sources[rid].hash if rid in model.sources else None
        elif kind in {"VerificationPattern", "VerificationObligation"}:
            groups["testDigest"][rid] = record
        elif kind in {"Requirement", "Component"}:
            groups["specDigest"][rid] = record
        elif kind in {"Trace", "Anchor"}:
            if kind == "Trace" and record["relation"] == "evidenced_by":
                continue
            groups["traceDigest"][rid] = record
    return {**{k: loader.digest(v) for k, v in groups.items()},
            "profileDigest": loader.digest(model.profiles[model.profile])}


def project_inputs_blocked(m):
    return m.fatal or any(d["blocking"] and d["ruleId"] in {
        "SCH-001", "ID-001", "REF-001", "VP-001", "VP-002", "SEC-001", "ANC-001"
    } for d in m.diagnostics)


def validate_run(m, run, current, command_checks=None, *, project_blocked=None):
    """Return independent validity and freshness. Invalid results are never counted."""
    errors = []
    if run.get("lifecycle") == "deprecated":
        return "deprecated", errors
    tool = run.get("tool", {})
    if (not isinstance(tool, dict) or any(not isinstance(tool.get(key), str) or not tool[key].strip()
                                         for key in ("name", "version"))):
        errors.append(("EV-003", "Missing tool name or version"))
    if loader.timestamp(run["endedAt"]) < loader.timestamp(run["startedAt"]):
        errors.append(("EV-003", "Run ends before start"))
    if run["profileId"] not in m.profiles:
        errors.append(("EV-001", "Unknown profile"))
    if run["profileId"] != m.profile:
        return "other_profile", errors
    for aid in run["artifacts"]:
        artifact = m.records.get(aid, {})
        if artifact.get("kind") == "Artifact" and m.profile not in artifact["profiles"]:
            errors.append(("EV-002", "Result artifact outside run profile: " + aid))
        elif aid not in m.sources or aid in m.stale:
            errors.append(("EV-002", "Missing or changed result artifact: " + aid))
    if run.get("commandArtifactId"):
        try:
            verify_command_artifact(m, run, run["commandArtifactId"])
            if command_checks is not None:
                command_checks[run["id"]] = "matched"
        except (ValueError, OSError, Changed) as exc:
            if command_checks is not None:
                command_checks[run["id"]] = "invalid"
            errors.append(("EV-003", "Invalid command artifact: " + str(exc)))
    seen = set()
    diagnostic_ids, pointers = set(), set()
    for diagnostic in run.get("edaDiagnostics", []):
        did, aid, pointer = (diagnostic[k] for k in ("id", "artifactId", "reportPointer"))
        source = m.sources.get(aid)
        location = diagnostic.get("location")
        target = m.sources.get(location["artifactId"]) if location else None
        if (did in diagnostic_ids or (aid, pointer) in pointers or aid not in run["artifacts"]
                or not source or source.hash != diagnostic["contentHash"]
                or m.records.get(aid, {}).get("artifactKind") not in {"log", "other"}
                or location and (not target or location["artifactId"] in m.stale
                                 or target.hash != location["contentHash"] or location["line"] > target.lines)):
            errors.append(("EV-002", "Invalid EDA diagnostic: " + did))
        diagnostic_ids.add(did)
        pointers.add((aid, pointer))
    measurement_ids = set()
    for measurement in run.get("edaMeasurements", []):
        mid, rid, aid = (measurement[k] for k in ("id", "requirementId", "artifactId"))
        req, source = m.records.get(rid, {}), m.sources.get(aid)
        if (mid in measurement_ids or req.get("kind") != "Requirement"
                or m.profile not in req.get("applicability", {}).get("profiles", [])
                or aid not in run["artifacts"] or not source
                or source.hash != measurement["contentHash"] or measurement["sourceLine"] > source.lines
                or m.records.get(aid, {}).get("artifactKind") not in {"log", "other"}):
            errors.append(("EV-002", "Invalid EDA measurement: " + mid))
        measurement_ids.add(mid)
    measurement_ids.clear()
    for measurement in run.get("coverageMeasurements", []):
        mid, rid, aid = (measurement[k] for k in ("id", "requirementId", "artifactId"))
        req = m.records.get(rid, {})
        if (mid in measurement_ids or req.get("kind") != "Requirement"
                or m.profile not in req.get("applicability", {}).get("profiles", [])
                or aid not in run["artifacts"] or m.records.get(aid, {}).get("artifactKind") != "coverage"
                or aid not in m.sources or m.sources[aid].hash != measurement["contentHash"]
                or measurement["covered"] > measurement["total"]):
            errors.append(("EV-002", "Invalid coverage measurement: " + mid))
        measurement_ids.add(mid)
    span_checks = defaultdict(list)
    for result in run["results"]:
        pid, cid, aid = (result[k] for k in ("patternId", "checkpointId", "artifactId"))
        pattern = m.records.get(pid, {})
        if ((pid, cid) in seen or loader.fields(pattern).get(cid) != "expected"
                or m.profile not in pattern.get("profiles", ())):
            errors.append(("EV-002", f"Unknown or duplicate checkpoint: {pid}/{cid}"))
        seen.add((pid, cid))
        if ((result["status"] in {"pass", "fail"} and (not aid or
                    m.records.get(aid, {}).get("artifactKind") not in {"log", "other"}))
                or (aid and aid not in run["artifacts"]) or not result["reason"].strip()):
            errors.append(("EV-002", f"Missing result evidence: {pid}/{cid}"))
        if "span" in result:
            span = result["span"]
            a = span["startLine"], span["startColumn"]
            b = span["endLine"], span["endColumn"]
            if not m.sources.get(aid) or a >= b:
                errors.append(("EV-002", f"Invalid evidence span: {pid}/{cid}"))
            else:
                span_checks[aid].append((pid, cid, a, b))
    # Validate all coordinates for one artifact with a bounded block reader.
    # Reading whole lines rejects valid long logs and repeats disk work per result.
    for aid, checks in span_checks.items():
        try:
            with ValidationReader(m.sources[aid]) as reader:
                for pid, cid, a, b in checks:
                    try:
                        reader.byte_offset(*a)
                        reader.byte_offset(*b)
                    except ValueError:
                        errors.append(("EV-002", f"Invalid evidence span: {pid}/{cid}"))
        except (Changed, OSError, UnicodeError):
            errors.append(("EV-002", f"Evidence source unavailable or changed: {aid}"))
    if errors:
        return "blocked", errors
    if run["provenance"] == "synthetic":
        return "demo", []
    if any(run["inputs"][k] != v for k, v in current.items()):
        return "stale", []
    if project_blocked is None:
        project_blocked = project_inputs_blocked(m)
    if project_blocked:
        return "blocked", [("EV-002", "Invalid project inputs")]
    return "current", []


def evaluate(m):
    from sael.verification.verification_result_gui import audit_checkpoint_record

    m.execution = {}
    m.execution_audit = {}
    m.execution_keys = {}
    m.runs = {}
    m.command_checks = {}
    runs = m.by_kind["EvidenceRun"]
    if not runs:
        return
    current = input_digests(m)
    # Evaluation only adds EV diagnostics, so project-input blockers are stable
    # across runs. Avoid rescanning the project diagnostics for every run.
    project_blocked = project_inputs_blocked(m)
    duplicates = Counter(r["runId"] for r in runs)
    observations = defaultdict(dict)
    audits = defaultdict(dict)
    stale = set()
    for r in runs:
        rid = r["id"]
        state, errors = validate_run(m, r, current, m.command_checks, project_blocked=project_blocked)
        if duplicates[r["runId"]] > 1:
            errors.append(("EV-003", "Duplicate run ID"))
        if errors:
            state = "blocked"
        m.runs[rid] = state
        for rule, message in errors:
            m.report(rule, rid, message)
        if state == "demo":
            m.report("EV-001", rid, "DEMO evidence excluded", warning=True)
        if state == "stale":
            m.report("EV-001", rid, "Stale evidence excluded", warning=True, partial=True)
        for result in r["results"]:
            key = result["patternId"], result["checkpointId"]
            if state == "current":
                observations[key][rid] = result["status"]
                audits[key][rid] = audit_checkpoint_record(
                    result["status"], state, r["provenance"], m.command_checks.get(rid, "unverified"),
                    result.get("artifactId"), result.get("span"))
            elif state == "stale":
                stale.add(key)

    obligations = defaultdict(set)
    undecided = set()
    assessed_acceptance = defaultdict(set)
    expected = defaultdict(set)
    linked = defaultdict(set)
    for ob in m.by_kind["VerificationObligation"]:
        if ob["profileId"] == m.profile and ob.get("lifecycle") != "deprecated":
            assessed_acceptance[ob["requirementId"]].add(ob["acceptanceId"])
            if loader.approved_na(m, ob):
                continue
            if ob["applicability"] != "applicable":
                undecided.add(ob["requirementId"])
            obligations[ob["requirementId"]].add(ob["id"])
    for p in m.by_kind["VerificationPattern"]:
        if m.profile not in p["profiles"] or p.get("lifecycle") == "deprecated":
            continue
        for cp in p["expected"]:
            for oid in cp["obligationRefs"]:
                req = m.records.get(oid, {}).get("requirementId")
                if oid in obligations.get(req, ()):
                    linked[req].add(oid)
                    expected[req].add((p["id"], cp["id"]))
    for req, keys in expected.items():
        m.execution_keys[req] = sorted(keys)
        run_ids = {rid for k in keys for rid in observations[k]}
        states = {s for k in keys for s in observations[k].values()}
        if "fail" in states:
            state = "fail"
        elif not states:
            state = "stale" if keys & stale else "not_run"
        elif (req not in m.records or req in undecided or len(run_ids) != 1 or linked[req] != obligations[req]
              or not {a["id"] for a in m.records.get(req, {}).get("acceptance", ())} <= assessed_acceptance[req] or any(
                not observations[k] for k in keys)):
            state = "incomplete"
        elif len(states) == 1:
            state = next(iter(states))
        else:
            state = "incomplete"
        m.execution[req] = state
        # Recorded verdicts and the strength of their evidence are independent.
        # In particular, a v1 PASS does not record comparison counts.
        audit_counts = Counter()
        for key in keys:
            entries = audits[key]
            label = ("NO_CURRENT" if not entries else "AMBIGUOUS" if len(entries) > 1
                     else next(iter(entries.values()))["status"])
            audit_counts[label] += 1
        m.execution_audit[req] = dict(checkpointCount=len(keys), counts=dict(sorted(audit_counts.items())))


def verify_command_artifact(m, run, artifact_id):
    """Verify recorded command bytes, without asserting that commands ran."""
    record = m.records.get(artifact_id, {})
    source = m.sources.get(artifact_id)
    if (artifact_id not in run['artifacts'] or record.get('artifactKind') != 'log'
            or source is None or artifact_id in m.stale or source.stamp[2] > 1024 * 1024):
        raise ValueError('EV-002: Invalid command artifact')
    with source.path.open('rb') as stream:
        source.check(stream)
        raw = stream.read(1024 * 1024 + 1)
        source.check(stream)
    if len(raw) > 1024 * 1024 or hashlib.sha256(raw).hexdigest() != source.hash:
        raise ValueError('EV-002: Command artifact changed')
    try:
        commands = json.loads(raw)
    except (ValueError, UnicodeError) as exc:
        raise ValueError('EV-003: Invalid command list') from exc
    if (not isinstance(commands, list) or not commands or len(commands) > 10000
            or any(not isinstance(cmd, list) or not cmd or len(cmd) > 1000
                   or any(not isinstance(arg, str) or '\0' in arg for arg in cmd) for cmd in commands)):
        raise ValueError('EV-003: Invalid command list')
    canonical = json.dumps(commands, separators=(',', ':')).encode()
    if hashlib.sha256(canonical).hexdigest() != run['inputs']['commandDigest']:
        raise ValueError('EV-003: Command digest mismatch')


def import_manifest(m, path, dry_run, *, command_artifact=None):
    run = loader.read_object(Path(path))
    return import_record(m, run, dry_run, command_artifact=command_artifact)


def import_manifest_serialized(m, path, dry_run, *, command_artifact=None):
    """CLI publication shares the project lock with Workbench writers."""
    if dry_run:
        return import_manifest(m, path, True, command_artifact=command_artifact)
    from sael.project.project_write_lock import publication_lock
    with publication_lock(m.root):
        current = loader.load(m.root, m.profile, verify=True)
        if current.snapshot_id != m.snapshot_id or current.fatal:
            raise ValueError("Project changed before evidence import")
        return import_manifest(current, path, False, command_artifact=command_artifact)


def import_record(m, run, dry_run, *, command_artifact=None):
    """Validate and optionally publish an in-memory EvidenceRun without overwriting."""
    declared = run.get('commandArtifactId')
    if declared and command_artifact is not None and declared != command_artifact:
        raise ValueError("EV-003: Command artifact differs from manifest")
    # The explicit import option is part of the published evidence. Preserve it
    # so a reload can repeat the same digest check rather than losing the link.
    if command_artifact is not None and not declared:
        run = dict(run, commandArtifactId=command_artifact)
    loader.validate(run)
    if run["kind"] != "EvidenceRun" or run["profileId"] != m.profile:
        raise ValueError("Expected an EvidenceRun for the selected profile")
    if m.fatal or any(d["ruleId"] == "ID-001" for d in m.diagnostics):
        raise ValueError("Invalid or duplicate project records")
    state, errors = validate_run(m, run, input_digests(m))
    if errors:
        raise ValueError("; ".join(rule + ": " + msg for rule, msg in errors))
    result = dict(id=run["id"], runId=run["runId"], state=state, dryRun=dry_run,
                  commandDigestVerified=bool(run.get('commandArtifactId')), written=False, existing=False)
    for old in m.by_kind["EvidenceRun"]:
        if old["runId"] == run["runId"]:
            if loader.digest(old) != loader.digest(run):
                raise ValueError("EV-003: manifest conflicts with existing run")
            return dict(result, existing=True)
    if run["id"] in m.records:
        raise ValueError("ID-001: duplicate record ID")
    folder = loader.safe_path(m.root, m.config["roots"]["sidecar"])
    folder = loader.safe_path(folder, "evidence")
    dest = loader.safe_path(folder, hashlib.sha256(run["runId"].encode()).hexdigest() + ".json")
    if m.ignored(folder) or m.ignored(dest) or dest.exists():
        raise ValueError("Ignored or conflicting evidence destination")
    if dry_run:
        return result
    folder.mkdir(exist_ok=True)
    # Stage on the same volume, then atomically publish without overwriting.
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as out:
        temp = Path(out.name)
    try:
        temp.write_bytes(json.dumps(run, ensure_ascii=False, separators=(",", ":")).encode())
        refreshed = loader.load(m.root, m.profile)
        if refreshed.snapshot_id != m.snapshot_id or refreshed.fatal:
            raise ValueError("Project changed during evidence import")
        os.link(temp, dest)
    finally:
        temp.unlink(missing_ok=True)
    return dict(result, written=True)
