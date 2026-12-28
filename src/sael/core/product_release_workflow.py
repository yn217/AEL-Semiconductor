"""Read-only release assessment and opt-in local decision history."""
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import model_loader
import product_integration as decisions
import product_integration_review as reviews
import release_gate


def _read_json(path):
    if path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError("release manifest exceeds size limit")
    return json.loads(path.read_text(encoding="utf8"))


def assess(model, manifest_name, review_dir=None, history_name=None, record=False, now=None):
    """Evaluate a project-relative manifest against the loaded project identity.

    Recording only appends a Core decision. Human approval is deliberately
    unavailable through this entry point.
    """
    root = model.root.resolve()
    manifest = model_loader.safe_path(root, str(manifest_name))
    data = _read_json(manifest)
    if not isinstance(data, dict) or not isinstance(data.get("scope"), dict):
        raise ValueError("release manifest requires scope")
    for key in ("gates", "evidence"):
        if not isinstance(data.get(key), list) or not all(isinstance(v, dict) for v in data[key]):
            raise ValueError(f"{key} must be an array of objects")
    scope = data["scope"]
    result = release_gate.evaluate(scope, data["gates"], data["evidence"], manifest.parent,
                                   data.get("requirementGates"), data.get("findings"))
    if not model.complete or scope.get("snapshotId") != model.snapshot_id or scope.get("profileId") != model.profile:
        result["blockers"].append({"code": "PROJECT_IDENTITY_UNVERIFIED", "target": "scope"})
        result["decision"] = "not_ready"
    stamp = now or datetime.now(timezone.utc).isoformat()
    decision = decisions.compute_decision(scope, result, stamp)
    response = {"snapshotId": model.snapshot_id, "profileId": model.profile,
                "gate": result, "decision": decision, "reviews": None}
    if review_dir:
        directory = model_loader.safe_path(root, str(review_dir))
        rows = [_read_json(model_loader.safe_path(root, str(p.relative_to(root))))
                for p in sorted(directory.glob("REV-*.json"))]
        paths = {name for row in rows if isinstance(row, dict)
                 for name in (row.get("targetDigests") or {}) if isinstance(name, str)}
        inventory = reviews.document_inventory(root)
        if inventory:
            paths.update(inventory)
        digests = {}
        for name in paths:
            try:
                digests[name] = release_gate.artifact_digest(root, name)
            except (OSError, ValueError, TypeError):
                pass
        evidence_records, evidence_digests = {}, {}
        for item in data.get("reviewEvidence", []) if isinstance(data.get("reviewEvidence"), list) else []:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                continue
            ref = item["id"]
            if ref in evidence_records:
                evidence_records[ref] = None
                continue
            evidence_records[ref] = item
            try:
                artifact = (manifest.parent / item["artifact"]).resolve().relative_to(root).as_posix()
                evidence_digests[ref] = reviews.current_file_digests(root, [artifact])[artifact]
            except (KeyError, OSError, TypeError, ValueError):
                pass
        response["reviews"] = reviews.summarize(rows, digests, inventory, evidence_records, evidence_digests)
        response["reviewScopeVerified"] = inventory is not None and response["reviews"]["allPass"]
        if not response["reviewScopeVerified"]:
            response["reviews"]["allPass"] = False
    if record and not history_name:
        raise ValueError("--record requires a history path")
    if history_name:
        history_path = model_loader.safe_path(root, str(history_name))
        registered = {Path(p).resolve() for p in getattr(model, "paths", {}).values()}
        artifacts = {(manifest.parent / item["artifact"]).resolve() for item in data["evidence"]
                     if isinstance(item.get("artifact"), str)}
        if (history_path == manifest or history_path.resolve() in registered | artifacts
                or history_path.suffix != ".jsonl"):
            raise ValueError("history must be a separate .jsonl file, outside registered sources")
        if record:
            _append(history_path, decision)
        response["history"] = _read_history(history_path)
        # History is informational. A stored approval never changes this
        # freshly computed Core decision.
    return response


def _read_history(path):
    if not path.exists():
        return []
    if path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError("release history exceeds size limit")
    rows = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines() if line.strip()]
    if any(not isinstance(row, dict) or row.get("decision") not in decisions.DECISIONS
           or not isinstance(row.get("scopeDigest"), str) or not isinstance(row.get("gateDigest"), str)
           for row in rows):
        raise ValueError("invalid release history")
    return rows


def _append(path, decision):
    if not path.parent.is_dir():
        raise ValueError("history parent directory must already exist")
    lock = path.with_name(path.name + ".lock")
    fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        os.close(fd)
        rows = _read_history(path)
        previous = path.read_bytes() if path.exists() else b""
        if previous and not previous.endswith(b"\n"):
            raise ValueError("Incomplete release history tail")
        if rows and all(rows[-1].get(k) == decision.get(k) for k in
                        ("scopeDigest", "gateDigest", "decision", "unresolvedRefs", "riskRefs")):
            return
        addition = (json.dumps(decision, ensure_ascii=False, sort_keys=True) + "\n").encode("utf8")
        if len(previous) + len(addition) > 32 * 1024 * 1024:
            raise ValueError("release history exceeds size limit")
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".release-", delete=False) as stream:
                temporary = stream.name
                stream.write(previous + addition)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
            temporary = None
        finally:
            if temporary is not None:
                Path(temporary).unlink(missing_ok=True)
    finally:
        lock.unlink()
