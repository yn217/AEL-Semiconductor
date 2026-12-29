"""Snapshot-bound review of historical evidence. Never promotes an old run to a current run.

The full profile input set is the conservative dependency boundary. A changed input
requires recheck and explicit human proof of the bounded dependency closure.
The local journal is trusted storage; callers must authenticate reviewers at the API boundary.
"""
import json
import sqlite3
import time
from collections import defaultdict, deque
from itertools import islice

import evidence
import model_loader as loader
from security_confidentiality import check_relative_path

RULE_VERSION = "impact-evidence-reuse/1"
STORE = ".sael/impact/evidence-reuse.sqlite3"
BASIS_FIELDS = ("projection", "assumptions", "checker", "stimulus", "toolPolicy", "dependencyClosure")


def _inputs(model):
    # Model snapshots are immutable after publication. Avoid hashing the entire
    # project again for every selected run in the viewer.
    value = getattr(model, "_impact_reuse_inputs", None)
    if value is None:
        value = evidence.input_digests(model)
        model._impact_reuse_inputs = value
    return value


def _record_hash(model, rid):
    record = model.records.get(rid)
    if record is None:
        return None
    return getattr(model, "record_digests", {}).get(rid) or loader.digest(record)


def _scope(model, run):
    """Resolve explicit checkpoint/obligation references in the old snapshot."""
    checkpoints, ids, missing = [], set(), set()
    for result in run.get("results", ()):
        pid, cid = result.get("patternId"), result.get("checkpointId")
        checkpoints.append((pid, cid))
        pattern = model.records.get(pid, {})
        matches = [cp for cp in pattern.get("expected", ()) if cp.get("id") == cid]
        if pattern.get("kind") != "VerificationPattern" or len(matches) != 1:
            missing.add(f"checkpoint:{pid}/{cid}")
            continue
        ids.add(pid)
        obligations = matches[0].get("obligationRefs", ())
        if not obligations:
            missing.add(f"obligation_scope:{pid}/{cid}")
        for oid in obligations:
            ob = model.records.get(oid, {})
            if ob.get("kind") != "VerificationObligation" or ob.get("profileId") != model.profile:
                missing.add(f"obligation:{oid}")
                continue
            ids.add(oid)
            rid = ob.get("requirementId")
            if model.records.get(rid, {}).get("kind") != "Requirement":
                missing.add(f"requirement:{rid}")
                continue
            ids.add(rid)
    if not checkpoints or len(checkpoints) != len(set(checkpoints)):
        missing.add("empty_or_duplicate_checkpoints")
    return sorted(checkpoints), ids, sorted(missing)


def _trace_index(model):
    index = getattr(model, "_impact_reuse_traces", None)
    if index is None:
        index = defaultdict(set)
        for rid, record in model.records.items():
            if record.get("kind") != "Trace":
                continue
            scope = record.get("scope", record.get("profiles", ()))
            if scope and model.profile not in scope:
                continue
            refs = [record.get("from", {}).get("id"), record.get("to", {}).get("id")]
            refs.extend(a.get("anchorId") for a in record.get("anchors", ()))
            for ref in refs:
                if ref:
                    index[ref].add(rid)
        model._impact_reuse_traces = index
    return index


def _dependencies(model, initial):
    """Bound the known positive dependency closure, including reverse traces.

    The index cannot prove absence of undeclared dependencies. Approval therefore
    also requires a human review of negative dependencies and search completeness.
    """
    trace_index = _trace_index(model)
    queue, seen, unresolved, manifest = deque(sorted(initial)), set(), set(), {}
    while queue:
        rid = queue.popleft()
        if rid in seen:
            continue
        if len(seen) >= 10000:
            unresolved.add("dependency_frontier_limit")
            break
        seen.add(rid)
        r = model.records.get(rid)
        if not r:
            unresolved.add("missing:" + str(rid))
            continue
        kind = r.get("kind")
        source = model.sources.get(rid)
        manifest[rid] = dict(recordDigest=_record_hash(model, rid), sourceDigest=getattr(source, "hash", None))
        refs = set(trace_index.get(rid, ())) if kind != "Artifact" else set()
        if kind == "Anchor":
            if rid not in getattr(model, "resolved", ()):
                unresolved.add("anchor:" + rid)
            refs.add(r.get("artifact"))
        elif kind == "Artifact":
            if source is None or rid in model.stale:
                unresolved.add("artifact:" + rid)
        elif kind == "Requirement":
            refs.update(r.get("sourceAnchors", ()))
            if r.get("parent"):
                refs.add(r["parent"])
        elif kind == "VerificationObligation":
            refs.add(r.get("requirementId"))
        elif kind == "VerificationPattern":
            refs.update(r.get("requirements", ()))
            for field in ("stimulus", "expected"):
                for item in r.get(field, ()):
                    refs.update(item.get("obligationRefs", ()))
        elif kind == "Trace":
            refs.update((r.get("from", {}).get("id"), r.get("to", {}).get("id")))
            refs.update(a.get("anchorId") for a in r.get("anchors", ()))
        for ref in sorted(refs, key=lambda x: str(x)):
            if ref:
                queue.append(ref)
            elif kind in {"Anchor", "VerificationObligation", "Trace"}:
                unresolved.add("empty_reference:" + rid)
    return manifest, sorted(unresolved)


def assess(baseline, current, run_id):
    """Return a conservative assessment; approval is read only by read_review.

    run_id is the EvidenceRun record ID, not its external runId. A changed
    project-wide input without a direct known dependency is pending recheck.
    """
    if baseline.root != current.root or baseline.profile != current.profile:
        raise ValueError("Snapshots must belong to the same project and profile")
    if baseline.config.get("projectId") != current.config.get("projectId"):
        raise ValueError("Project identity changed")
    if not baseline.snapshot_id or not current.snapshot_id:
        raise ValueError("Snapshot identity required")
    if baseline.snapshot_id == current.snapshot_id:
        raise ValueError("Choose distinct snapshots")
    out = dict(runRecordId=run_id, oldDigest=baseline.snapshot_id, newDigest=current.snapshot_id,
               profile=current.profile, ruleVersion=RULE_VERSION, applicability="UNKNOWN",
               currentPass=False, reasons=[], binding=None, bindingDigest=None)
    run = baseline.records.get(run_id, {})
    if run.get("kind") != "EvidenceRun":
        out["reasons"].append("old_run_missing")
        return out
    out["runId"] = run.get("runId")
    out["recordedResults"] = [dict(patternId=r.get("patternId"), checkpointId=r.get("checkpointId"),
                                   status=r.get("status")) for r in run.get("results", ())]
    if (run.get("profileId") != baseline.profile or run.get("provenance") not in {"real", "imported"}
            or run.get("lifecycle") == "deprecated" or getattr(baseline, "runs", {}).get(run_id) != "current"):
        out["reasons"].append("old_run_not_validated_for_profile")
        return out
    old_inputs, new_inputs = _inputs(baseline), _inputs(current)
    recorded_inputs = run.get("inputs", {})
    if any(recorded_inputs.get(k) != v for k, v in old_inputs.items()):
        out["reasons"].append("old_run_input_mismatch")
        return out
    if (not run.get("commandArtifactId") or
            getattr(baseline, "command_checks", {}).get(run_id) != "matched" or
            not recorded_inputs.get("commandDigest")):
        out["reasons"].append("command_unverified")
        return out
    # The original run and its output bytes are immutable. A missing or
    # replaced record must never be interpreted as the same evidence.
    if _record_hash(baseline, run_id) != _record_hash(current, run_id):
        out["reasons"].append("old_run_missing_or_modified")
        return out
    artifacts = {}
    for aid in sorted(set(run.get("artifacts", ())) | {run["commandArtifactId"]}):
        a, b = baseline.sources.get(aid), current.sources.get(aid)
        if (a is None or b is None or aid in baseline.stale or aid in current.stale
                or a.hash != b.hash or not a.hash):
            out["reasons"].append("evidence_artifact_unavailable_or_changed:" + aid)
        else:
            artifacts[aid] = a.hash
    if out["reasons"]:
        return out
    checkpoints, ids, missing = _scope(baseline, run)
    if missing:
        out["reasons"].extend(missing)
        return out
    old_deps, old_unresolved = _dependencies(baseline, ids)
    new_deps, new_unresolved = _dependencies(current, ids)
    unresolved = sorted(set(old_unresolved) | set(new_unresolved))
    if unresolved:
        out.update(applicability="PENDING_RECHECK", reasons=["dependency_closure_unresolved"],
                   unresolvedScope=unresolved)
        return out
    changed_ids = sorted(rid for rid in old_deps.keys() | new_deps.keys()
                         if old_deps.get(rid) != new_deps.get(rid))
    changed_inputs = sorted(k for k, v in old_inputs.items() if new_inputs.get(k) != v)
    out["changedDependencies"] = changed_ids
    out["changedInputs"] = changed_inputs
    if changed_ids:
        out.update(applicability="STALE", reasons=["scoped_dependency_changed"])
        return out
    binding = dict(oldDigest=baseline.snapshot_id, newDigest=current.snapshot_id, profile=current.profile,
                   projectId=current.config["projectId"], ruleVersion=RULE_VERSION,
                   scope=dict(runRecordId=run_id, runId=run["runId"], checkpoints=checkpoints),
                   dependencySet=dict(oldProfileInputs=old_inputs, newProfileInputs=new_inputs,
                                      commandDigest=recorded_inputs["commandDigest"],
                                      evidenceArtifacts=artifacts, records=old_deps,
                                      runDigest=_record_hash(baseline, run_id)))
    out.update(applicability="PENDING_RECHECK" if changed_inputs else "REUSE_CANDIDATE",
               binding=binding, bindingDigest=loader.digest(binding),
               reasons=["profile_inputs_changed_scope_not_proven" if changed_inputs else "explicit_semantic_review_required"])
    return out


def _path(root):
    path = check_relative_path(root, STORE)
    for suffix in ("-wal", "-shm", "-journal"):
        check_relative_path(root, STORE + suffix)
    return path


def _open(root, write=False):
    path = _path(root)
    if not write:
        return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) if path.is_file() else None
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    db.execute("""CREATE TABLE IF NOT EXISTS reviews (
        binding TEXT NOT NULL, version INTEGER NOT NULL, request_id TEXT NOT NULL UNIQUE,
        request_digest TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(binding,version))""")
    return db


def read_review(baseline, current, run_id):
    """Apply only the latest local review for the exact recomputed binding."""
    result = assess(baseline, current, run_id)
    result.update(reviewVersion=0, review=None)
    if not result.get("bindingDigest"):
        return result
    db = _open(current.root)
    if db is None:
        return result
    try:
        row = db.execute("SELECT version,body FROM reviews WHERE binding=? ORDER BY version DESC LIMIT 1",
                         (result["bindingDigest"],)).fetchone()
    finally:
        db.close()
    if row:
        review = json.loads(row[1])
        result.update(reviewVersion=row[0], review=review)
        if review.get("decision") == "approved":
            cert = review.get("certificate", {})
            if (cert.get("bindingDigest") == result["bindingDigest"] and
                    cert.get("binding") == json.loads(json.dumps(result["binding"])) and
                    _valid_basis(cert.get("semanticInvariantBasis")) and
                    _valid_change_basis(cert.get("inputChangeBasis"), result["changedInputs"]) and
                    cert.get("dependencyComplete") is True and cert.get("unresolvedScope") == [] and
                    cert.get("frontier") == [] and cert.get("approval", {}).get("actor")):
                result.update(applicability="REUSED_APPROVED", reasons=["explicit_review_approved"],
                              reusedResults=result["recordedResults"])
            else:
                result.update(applicability="UNKNOWN", reasons=["invalid_stored_certificate"])
    return result


def public_review(result, limit=20):
    """Bound the wire preview while retaining the full server-side binding digest."""
    out = dict(result)
    binding = result.get("binding")
    if binding:
        scope = dict(binding["scope"])
        checkpoints = scope.get("checkpoints", [])
        scope.update(checkpointCount=len(checkpoints), checkpoints=checkpoints[:limit])
        dependencies = dict(binding["dependencySet"])
        records = dependencies.get("records", {})
        dependencies.update(recordCount=len(records), records=dict(islice(records.items(), limit)))
        artifacts = dependencies.get("evidenceArtifacts", {})
        dependencies.update(evidenceArtifactCount=len(artifacts), evidenceArtifacts=dict(islice(artifacts.items(), limit)))
        out["binding"] = dict(binding, scope=scope, dependencySet=dependencies)
    for key in ("recordedResults", "reusedResults", "changedDependencies", "unresolvedScope", "reasons"):
        if isinstance(out.get(key), list):
            out[key + "Count"] = len(out[key])
            out[key] = out[key][:limit]
    if isinstance(out.get("review"), dict) and out["review"].get("certificate"):
        review = dict(out["review"])
        certificate = dict(review["certificate"])
        certificate.pop("binding", None)
        review["certificate"] = certificate
        out["review"] = review
    return out


def review_page(result, binding_digest, section, offset, limit=50):
    """Page the full server-side review projection for one immutable binding."""
    if not binding_digest or binding_digest != result.get("bindingDigest"):
        raise ValueError("Evidence binding changed")
    if type(offset) is not int or offset < 0 or offset > 10**9 or not 1 <= limit <= 100:
        raise ValueError("Invalid review page")
    binding = result.get("binding") or {}
    deps = binding.get("dependencySet", {})
    sources = {
        "records": deps.get("records", {}),
        "artifacts": deps.get("evidenceArtifacts", {}),
        "checkpoints": binding.get("scope", {}).get("checkpoints", []),
        "results": result.get("recordedResults", []),
        "changedDependencies": result.get("changedDependencies", []),
        "unresolvedScope": result.get("unresolvedScope", []),
    }
    if section not in sources:
        raise ValueError("Invalid review section")
    values = sources[section]
    if isinstance(values, dict):
        values = list(values.items())
    end = min(offset + limit, len(values))
    return dict(bindingDigest=binding_digest, section=section, total=len(values),
                items=values[offset:end], nextOffset=end if end < len(values) else None)


def _text(value, name, limit=4000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or "\0" in value:
        raise ValueError("Invalid " + name)
    return value.strip()


def _valid_basis(basis):
    return (isinstance(basis, dict) and set(basis) == set(BASIS_FIELDS) and
            all(isinstance(basis[k], str) and 0 < len(basis[k].strip()) <= 4000 and "\0" not in basis[k]
                for k in BASIS_FIELDS))


def _valid_change_basis(basis, changed_inputs):
    return (isinstance(basis, dict) and set(basis) == set(changed_inputs) and
            all(isinstance(v, str) and 0 < len(v.strip()) <= 4000 and "\0" not in v
                for v in basis.values()))


def record_review(baseline, current, run_id, *, expected_digest, expected_version, request_id,
                  actor, decision, reason, basis=None, dependency_complete=False,
                  unresolved_scope=None, frontier=None, input_change_basis=None):
    """Append a CAS/idempotent decision with a self-declared reviewer label.

    Approval requires an explicit semantic review of all six dimensions and a
    complete dependency assertion. This does not execute or modify a run.
    """
    result = assess(baseline, current, run_id)
    if not result.get("bindingDigest") or expected_digest != result["bindingDigest"]:
        raise ValueError("Evidence binding is no longer a reuse candidate")
    if type(expected_version) is not int or expected_version < 0:
        raise ValueError("Invalid expected version")
    request_id = _text(request_id, "request ID", 200)
    actor = _text(actor, "actor", 200)
    reason = _text(reason, "reason")
    if decision not in {"approved", "rejected", "deferred", "revoked"}:
        raise ValueError("Invalid decision")
    if input_change_basis is None:
        input_change_basis = {}
    if (type(dependency_complete) is not bool or not isinstance(basis, (dict, type(None)))
            or isinstance(basis, dict) and (set(basis) - set(BASIS_FIELDS) or any(
                not isinstance(v, str) or len(v) > 4000 or "\0" in v for v in basis.values()))
            or not isinstance(input_change_basis, dict) or set(input_change_basis) - set(result["changedInputs"])
            or any(not isinstance(v, str) or len(v) > 4000 or "\0" in v for v in input_change_basis.values())
            or any(v is not None and (not isinstance(v, list) or len(v) > 200 or any(
                not isinstance(item, str) or len(item) > 4000 or "\0" in item for item in v)
                ) for v in (unresolved_scope, frontier))):
        raise ValueError("Invalid review evidence fields")
    if decision == "approved" and (not _valid_basis(basis) or dependency_complete is not True
                                   or not _valid_change_basis(input_change_basis, result["changedInputs"])
                                   or unresolved_scope != [] or frontier != []):
        raise ValueError("Complete semantic basis and resolved dependency scope required")
    payload = dict(bindingDigest=expected_digest, expectedVersion=expected_version, requestId=request_id,
                   actor=actor, decision=decision, reason=reason, basis=basis,
                   inputChangeBasis=input_change_basis, dependencyComplete=dependency_complete,
                   unresolvedScope=unresolved_scope, frontier=frontier)
    request_digest = loader.digest(payload)
    db = _open(current.root, write=True)
    try:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute("SELECT request_digest,body FROM reviews WHERE request_id=?", (request_id,)).fetchone()
        if previous:
            if previous[0] != request_digest:
                raise ValueError("Request ID reused with different content")
            db.execute("COMMIT")
            return json.loads(previous[1])
        row = db.execute("SELECT version,body FROM reviews WHERE binding=? ORDER BY version DESC LIMIT 1",
                         (expected_digest,)).fetchone()
        version = row[0] if row else 0
        if version != expected_version:
            raise ValueError("Review version conflict")
        if decision == "revoked" and (not row or json.loads(row[1]).get("decision") != "approved"):
            raise ValueError("Only an approved review can be revoked")
        review = dict(version=version + 1, requestId=request_id, decision=decision, actor=actor,
                      actorKind="self_declared", identityVerified=False,
                      reason=reason, at=time.time(), bindingDigest=expected_digest)
        if decision == "approved":
            review["certificate"] = dict(binding=result["binding"], bindingDigest=expected_digest,
                semanticInvariantBasis=basis, inputChangeBasis=input_change_basis,
                dependencyComplete=True, unresolvedScope=[], frontier=[],
                approval=dict(actor=actor, actorKind="self_declared", identityVerified=False,
                              reason=reason, requestId=request_id, at=review["at"]))
        body = json.dumps(review, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        db.execute("INSERT INTO reviews VALUES (?,?,?,?,?)",
                   (expected_digest, version + 1, request_id, request_digest, body))
        db.execute("COMMIT")
        return json.loads(body)
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise
    finally:
        db.close()
