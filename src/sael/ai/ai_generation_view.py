"""Read-only, requirement-scoped generation workbench projection."""
from ai_verification_generation_model import split_leaf_targets
from contextlib import closing
import json
import sqlite3


def _queue_results(model, targets):
    """Read a separately persisted generation queue without creating or changing it."""
    if not getattr(model, "root", None):
        return [], None
    from sael.source.model_loader import safe_path
    import sael.core.exploration_queue as queue
    from ai_verification_generation import validate_structured_candidate

    name = ".sael-workbench/verification-generation.sqlite"
    for suffix in ("", "-journal", "-wal", "-shm"):
        safe_path(model.root, name + suffix)
    path = safe_path(model.root, name)
    if not path.is_file():
        return [], None
    targets_by_key = {(t["targetKey"]["obligationId"], t["targetKey"]["profileId"],
                       t["targetKey"].get("caseId"), t["targetKey"].get("expectationId"),
                       str(t["targetKey"]["viewpointVersion"])): t for t in targets}
    wanted = {key: target["targetKey"] for key, target in targets_by_key.items()}
    if not wanted:
        return [], {"state": "empty"}
    # The library serializes viewpoint versions as strings such as "v1";
    # the source model stores the same revision as an integer.
    encoded = [json.dumps([*key[:4], version], ensure_ascii=False)
               for key in wanted for version in (key[4], "v" + key[4])]
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        if queue._schema_signature(conn) != queue._queue_signature():
            raise ValueError("Unsupported generation queue schema")
        runs = conn.execute(
            "SELECT * FROM exploration_run WHERE project_id=? AND snapshot_id=? AND profile_id=? "
            "ORDER BY updated_at DESC,run_id DESC",
            (model.config["projectId"], model.snapshot_id, model.profile)).fetchall()
        if not runs:
            return [], {"state": "stale", "reason": "No queue for the current snapshot and profile"}
        # Each target belongs to the most recently updated matching run.
        seen, results = set(), []
        for run in runs:
            if run["state"] in ("stale", "canceled"):
                continue
            placeholders = ",".join("?" for _ in encoded)
            for item in conn.execute("SELECT * FROM exploration_item WHERE run_id=? AND target_key IN (" +
                                     placeholders + ")", (run["run_id"], *encoded)):
                try:
                    raw = json.loads(item["target_key"])
                    if not isinstance(raw, list) or len(raw) != 5:
                        continue
                    version = str(raw[4])
                    if version.startswith("v") and version[1:].isdecimal():
                        version = version[1:]
                    key = (raw[0], raw[1], raw[2], raw[3], version)
                    if key not in wanted or key in seen:
                        continue
                    seen.add(key)
                    output = json.loads(item["output_json"] or "{}")
                    if not isinstance(output, dict):
                        output = {}
                    if "records" in output and (
                            output.get("snapshotId") != model.snapshot_id or
                            output.get("profileId") != model.profile or
                            output.get("inputDigest") != run["input_digest"]):
                        results.append(dict(targetKey=wanted[key], snapshotId="",
                                            status="stale", reason="Output context mismatch"))
                        continue
                    records = output.get("records", []) if item["status"] in ("needs_review", "reviewed") else []
                    candidates = []
                    for record in records:
                        if not isinstance(record, dict):
                            continue
                        candidate = record.get("candidate", {})
                        independent = record.get("independent", {})
                        checks = independent.get("checks", {}) if isinstance(independent, dict) else {}
                        if (not isinstance(candidate, dict) or candidate.get("expectedOrigin") == "TBD" or
                                validate_structured_candidate(candidate, item["target_key"],
                                                              set(targets_by_key[key]["specAnchors"])) or
                                not independent.get("reviewer") or not independent.get("generator") or
                                independent.get("reviewer") == independent.get("generator") or
                                not all(checks.get(k) is True for k in
                                        ("sideEffect", "retention", "conditionInversion"))):
                            continue
                        candidates.append(dict(candidate,
                            refutation=record.get("independent"),
                            duplicateOf=record.get("duplicates", [])))
                    invalid = item["status"] in ("needs_review", "reviewed") and not candidates
                    results.append(dict(targetKey=wanted[key], snapshotId=model.snapshot_id,
                                        status="blocked" if invalid else item["status"],
                                        reason="Candidate evidence failed validation" if invalid else output.get("reason"),
                                        candidates=candidates, attempts=item["attempts"]))
                except (ValueError, TypeError, KeyError, AttributeError):
                    continue
        return results, {"state": "available" if seen else "empty"}


def _spec_anchor(model, ref):
    return (model.records.get(ref, {}).get("kind") == "Anchor"
            and model.records.get(model.records[ref].get("artifact"), {}).get("artifactKind") == "spec")


def page(model, requirement_id, offset=0, limit=100):
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid generation window")
    req = model.records.get(requirement_id)
    if not req or req.get("kind") != "Requirement":
        raise ValueError("Requirement not found")
    anchors = [a for a in req.get("sourceAnchors", [])
               if model.records.get(a, {}).get("kind") == "Anchor"]
    own_anchors = {}
    obligations = []
    for o in model.by_kind.get("VerificationObligation", []):
        if o.get("requirementId") != requirement_id or o.get("profileId") != model.profile or o.get("lifecycle") == "deprecated":
            continue
        own_anchors[o["id"]] = [a for a in o.get("sourceAnchorRefs") or [] if _spec_anchor(model, a)]
        obligations.append(dict(o, sourceAnchorRefs=own_anchors[o["id"]]))
    obligation_ids = {o["id"] for o in obligations}
    cases = []
    for case in model.by_kind.get("InteractionCase", []):
        if case.get("profileId") != model.profile or case.get("lifecycle") == "deprecated":
            continue
        # A case may contain expectations for several requirements. Only
        # explicit obligation links join a target to this requirement.
        linked = []
        for exp in case.get("expectations", []):
            refs = exp.get("obligationRefs", [])
            value = exp.get("expectation", {})
            resolved = [a for a in value.get("sourceAnchorRefs", [])
                        if model.records.get(a, {}).get("kind") == "Anchor"]
            exp = dict(exp, expectation=dict(value, sourceAnchorRefs=resolved))
            if any(ref in obligation_ids for ref in refs):
                linked.append(dict(exp, obligationRefs=[ref for ref in refs if ref in obligation_ids]))
            elif not refs and set(anchors).intersection(
                    resolved):
                linked.append(exp)
        if linked:
            cases.append(dict(case, expectations=linked))
    split = split_leaf_targets([req], obligations, cases, model.profile)
    targets = []
    for row in split["targets"]:
        ob, profile, case, expectation, version = row["key"]
        targets.append(dict(targetKey=dict(obligationId=ob, profileId=profile, caseId=case,
                                           expectationId=expectation, viewpointVersion=version),
                            viewpoint=row["viewpoint"], state=row["state"], reason=row["reason"],
                            specAnchors=own_anchors.get(ob, []), specText=req.get("statement", "")))
    window = targets[offset:offset + limit]
    results, queue = _queue_results(model, window)
    return dict(targets=window, total=len(targets),
                nextOffset=offset + limit if offset + limit < len(targets) else None,
                unresolved=split["unresolved"],
                proposals=[dict(p, obligationRef=p.get("obligationRef")) for p in split["proposals"]],
                mergeCandidates=split["mergeCandidates"], results=results, queue=queue,
                executionAvailable=False)
