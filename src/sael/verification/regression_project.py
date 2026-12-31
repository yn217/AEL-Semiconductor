"""Read-only, snapshot-pinned regression projection (docs/63). No runner is invoked."""
import json
import re
from pathlib import Path

from sael.verification import regression_management as management
from sael.verification import regression_model as model

SOURCE = "analysis/regression-management.json"
CONFIG = ("rtlHash", "specHash", "verifHash", "compileDigest", "runOptionsDigest", "toolVersion")
AUDIT_COUNTS = ("comparedCount", "uncomparedAtEnd")
AUDIT_FLAGS = ("checkersEvaluated", "disabledChecks", "timedOut")
SECRET = re.compile(r"token|secret|password|passwd|api[-_]?key|credential|auth|access[-_]?key", re.I)
SECRET_HEADER = re.compile(r"((?:proxy-)?authorization|cookie|x-api-key)(\s*:\s*)[\s\S]*$", re.I)
URL_USERINFO = re.compile(r"(//[^/\s:@]+:)[^/\s@]+@")


def public_command(command):
    """Never return environment values. Mask sensitive argument values before transport."""
    if not isinstance(command, dict) or not isinstance(command.get("argv"), list):
        return None
    if not all(isinstance(a, str) for a in command["argv"]):
        return None
    args, hide = [], False
    for arg in command["argv"]:
        if hide:
            args.append("***")
            hide = False
            continue
        arg = URL_USERINFO.sub(r"\1***@", arg)
        header = SECRET_HEADER.search(arg)
        if header:
            args.append(arg[:header.start()] + header.group(1) + header.group(2) + "***")
            continue
        if "=" in arg and SECRET.search(arg.split("=", 1)[0]):
            args.append(arg.split("=", 1)[0] + "=***")
            continue
        if SECRET.search(arg) and arg.startswith(("-", "+")):
            args.append(arg)
            hide = True
            continue
        args.append(arg)
    return dict(argv=args, version=command.get("version") if isinstance(command.get("version"), str) else "unknown")


def project_view(project, snapshot_id, profile_id):
    """Read pinned plans, attempts and EvidenceRuns. Reject conflicts as a whole."""
    from sael.source.model_loader import safe_path
    from sael.source.preview_file import read_preview
    base = dict(snapshotId=snapshot_id, profileId=profile_id, batches=[])
    path = safe_path(Path(project), SOURCE)
    if not path.is_file():
        return dict(base, status="unknown", reason="regression_not_registered")
    try:
        raw, source_digest = read_preview(path)
        data = json.loads(raw)
        if data.get("kind") != "regression-management-candidate":
            raise ValueError("invalid kind")
        if data.get("snapshotId") != snapshot_id:
            return dict(base, status="rejected", reason="snapshot_mismatch")
        batches, seen_batches, run_ids, manifests = [], set(), set(), {}
        for manifest in data.get("manifests", []):
            run_id = manifest.get("runId")
            if not isinstance(run_id, str) or not run_id or manifest.get("snapshotId") != snapshot_id:
                raise ValueError("manifest scope")
            fingerprint = management.digest(manifest)
            if run_id in manifests and manifests[run_id][0] != fingerprint:
                raise ValueError("manifest conflict")
            manifests[run_id] = (fingerprint, manifest)
        runs = data.get("evidenceRuns", [])
        if not isinstance(runs, list):
            raise ValueError("invalid evidence runs")
        by_run = {}
        for run in runs:
            run_id = run.get("runId")
            if not isinstance(run_id, str) or not run_id or run_id in by_run:
                raise ValueError("invalid or duplicate evidence run")
            by_run[run_id] = run
        for batch in data["batches"]:
            plan, attempts = batch["plan"], batch["attempts"]
            if model.validate_plan(plan) or plan["snapshotId"] != snapshot_id or plan["id"] in seen_batches:
                raise ValueError("invalid or duplicate plan")
            seen_batches.add(plan["id"])
            targets = {management.target_key(t): t for t in plan["requiredTargets"]}
            if model.validate_attempts(attempts, targets):
                raise ValueError("invalid attempts")
            rows = []
            for attempt in attempts:
                run_id = attempt.get("runId")
                if run_id and run_id in run_ids:
                    raise ValueError("runId reused")
                if run_id:
                    run_ids.add(run_id)
                target = targets[attempt["targetKey"]]
                if target["profileId"] != profile_id:
                    continue
                manifest = manifests.get(run_id, (None, {}))[1]
                if manifest and (manifest.get("profileId") != profile_id or manifest.get("revision") != plan["revision"]):
                    raise ValueError("manifest scope mismatch")
                evidence = by_run.get(run_id, {})
                if evidence and (evidence.get("snapshotId") != snapshot_id or evidence.get("profileId") != profile_id):
                    raise ValueError("evidence scope mismatch")
                for source in (manifest, evidence):
                    if any(k in source and (type(source[k]) is not type(v) or source[k] != v)
                           for k, v in target.items()):
                        raise ValueError("recorded target differs from plan")
                provenance = str(evidence.get("provenance") or "").lower()
                # A run ID alone does not bind a result to this test/seed or
                # compile configuration. Require the manifest's complete
                # frozen target before using its evidence as a current result.
                missing_binding = [k for k, v in target.items() if k not in manifest or
                                   type(manifest[k]) is not type(v) or manifest[k] != v]
                if manifest.get("revision") != plan["revision"]:
                    missing_binding.append("revision")
                target_bound = bool(manifest) and not missing_binding
                usable = (target_bound and provenance in ("tool", "simulation", "actual") and
                          all(source.get("synthetic", False) is False and
                              source.get("freshness", "current") == "current" and
                              source.get("evidence", "CURRENT") == "CURRENT"
                              for source in (evidence, manifest)))
                checkpoints = []
                if usable:
                    seen_checkpoints = set()
                    for result in evidence.get("results", []):
                        checkpoint_id = f'{result["patternId"]}/{result["checkpointId"]}'
                        if checkpoint_id in seen_checkpoints:
                            raise ValueError("duplicate checkpoint")
                        seen_checkpoints.add(checkpoint_id)
                        checkpoints.append(dict(id=checkpoint_id, status=result["status"]))
                required = batch.get("requiredCheckpointIds", {}).get(attempt["targetKey"])
                row = dict(attempt, **target, snapshotId=snapshot_id,
                           provenance=provenance or "unknown", checkpoints=checkpoints,
                           requiredCheckpointIds=required if isinstance(required, list) else [],
                           compileOk=manifest.get("compileOk") if usable else None,
                           evidenceBinding="bound" if target_bound else "incomplete",
                           incompleteBindingFields=missing_binding)
                row.update({k: manifest.get(k) for k in CONFIG if k not in ("compileDigest", "runOptionsDigest")})
                # Project only explicitly recorded audit values. Absence is not zero.
                if usable:
                    for key in AUDIT_COUNTS + AUDIT_FLAGS:
                        if key not in evidence:
                            continue
                        value = evidence[key]
                        if key in AUDIT_COUNTS:
                            if type(value) is not int or value < 0:
                                raise ValueError("invalid comparison count")
                        elif type(value) is not bool:
                            raise ValueError("invalid comparison flag")
                        row[key] = value
                row["logRef"] = manifest.get("logRef") if usable else None
                row["waveRef"] = manifest.get("waveRef") if usable else None
                row["command"] = public_command(manifest.get("command"))
                rows.append(row)
            selected = [t for t in plan["requiredTargets"] if t["profileId"] == profile_id]
            if selected:
                batches.append(dict(id=plan["id"], revision=plan["revision"], requiredTargets=selected, attempts=rows))
        return dict(base, status="ok", batches=batches, source=SOURCE, sourceDigest=source_digest)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return dict(base, status="rejected", reason="invalid_regression")
