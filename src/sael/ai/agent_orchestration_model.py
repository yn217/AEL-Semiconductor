"""Role/permission contract for AI agent orchestration (docs/85 7.1). Candidate data only."""

ROLES = {
    "inventory": {"inputs": {"source_index"}, "outputs": {"source_unit_ledger"},
                  "forbidden": {"exclude_source_silently"}},
    "author": {"inputs": {"evidence", "chapter_plan"}, "outputs": {"requirement_draft"},
               "forbidden": {"decide_design"}},
    "linker": {"inputs": {"requirement", "ir"}, "outputs": {"trace_candidate"},
               "forbidden": {"approve"}},
    "planner": {"inputs": {"obligation", "case"}, "outputs": {"pattern_candidate"},
                "forbidden": {"fabricate_expectation"}},
    "counter_reviewer": {"inputs": {"source", "target"}, "outputs": {"independent_finding"},
                         "forbidden": {"reference_first_conclusion"}},
    "integrator": {"inputs": {"candidates_both_sides", "machine_diagnostic"},
                   "outputs": {"integration_proposal"},
                   "forbidden": {"drop_one_sided_finding_silently"}},
    "validator": {"inputs": {"type", "reference", "revision"}, "outputs": {"deterministic_diagnostic"},
                  "forbidden": {"fake_semantic_assurance"}},
    "human": {"inputs": {"candidate", "evidence"}, "outputs": {"review"}, "forbidden": set()},
}
FIRST_RESULT_INPUTS = {"first_conclusion", "author_output", "linker_output", "planner_output"}
FORBIDDEN_ACTIONS = {"shell", "canonical_write", "external_exec"} | set().union(
    *(role["forbidden"] for role in ROLES.values()))
FORBIDDEN_ACTIONS.discard("approve")  # Human approval is delegated to existing permissions.


def validate_context(task, manifest):
    """Bind a role's permitted context to the exact task input version."""
    if not isinstance(manifest, dict):
        return {"status": "rejected", "reasons": ["invalid-manifest"]}
    refs = manifest.get("inputs")
    if not isinstance(refs, dict) or any(
            not isinstance(k, str) or not k or not isinstance(v, (list, tuple))
            or any(not isinstance(ref, str) or not ref.strip() for ref in v)
            or len(set(v)) != len(v) for k, v in refs.items()):
        return {"status": "rejected", "reasons": ["invalid-input-references"]}
    result = check_task({"role": task.role, "inputs": list(manifest.get("inputs", {})),
                         "outputs": manifest.get("outputs", []),
                         "actions": manifest.get("actions", []),
                         "input_version": manifest.get("inputDigest"),
                         "current_version": task.inputDigest})
    reasons = list(result["reasons"])
    if manifest.get("id") != task.contextManifestRef:
        reasons.append("manifest-reference-mismatch")
    if manifest.get("targetKey") != task.targetKey:
        reasons.append("target-mismatch")
    if not manifest.get("inputDigest"):
        reasons.append("input-version-missing")
    for field in ("snapshotId", "profileId", "modelVersion", "promptVersion"):
        expected = getattr(task, field, None)
        if expected is not None and manifest.get(field) != expected:
            reasons.append(field + "-mismatch")
    if task.role == "counter_reviewer" and not refs.get("source"):
        reasons.append("source-evidence-missing")
    if task.role == "counter_reviewer" and "target" in refs and list(refs["target"]) != [task.targetKey]:
        reasons.append("target-reference-mismatch")
    if task.role in ROLES and task.role != "counter_reviewer":
        for name in sorted(ROLES[task.role]["inputs"]):
            if not refs.get(name):
                reasons.append("input-evidence-missing:" + name)
    if reasons and result["status"] != "unknown":
        return {"status": "rejected", "reasons": reasons}
    if any(r != "human-authority-defers-to-existing-permissions" for r in reasons):
        return {"status": "rejected", "reasons": reasons}
    return result


def check_task(task):
    """Return {'status': 'ok'|'rejected'|'unknown', 'reasons': [...]}.
    Unknown role or unspecified human authority is 'unknown', never a confirmed pass."""
    reasons = []
    role = task.get("role") if isinstance(task, dict) else None
    spec = ROLES.get(role) if isinstance(role, str) else None
    if spec is None:
        return {"status": "unknown", "reasons": ["unknown-role"]}
    fields = []
    for key in ("inputs", "outputs", "actions"):
        value = task.get(key)
        if value is None:
            value = []
        if not isinstance(value, (list, tuple, set, frozenset)) or any(
                not isinstance(v, str) or not v for v in value):
            return {"status": "rejected", "reasons": ["invalid-field:" + key]}
        fields.append(set(value))
    inputs, outputs, actions = fields
    if role == "counter_reviewer" and inputs & FIRST_RESULT_INPUTS:
        reasons.append("first-result-reference")
    bad_in = inputs - spec["inputs"] - (FIRST_RESULT_INPUTS if role == "counter_reviewer" else set())
    if bad_in:
        reasons.append("input-not-allowed:" + ",".join(sorted(bad_in)))
    if outputs - spec["outputs"]:
        reasons.append("output-not-allowed:" + ",".join(sorted(outputs - spec["outputs"])))
    unknown_actions = []
    for action in sorted(actions):
        if action in FORBIDDEN_ACTIONS:
            reasons.append("forbidden-action:" + action)
        elif action == "approve" and role != "human":
            reasons.append("forbidden-action:approve")
        elif action != "approve":
            unknown_actions.append(action)
    task_ver, cur_ver = task.get("input_version"), task.get("current_version")
    if task_ver is not None and cur_ver is not None and task_ver != cur_ver:
        reasons.append("version-mismatch")
    if reasons:
        return {"status": "rejected", "reasons": reasons}
    if unknown_actions:
        return {"status": "unknown", "reasons": ["unknown-action:" + ",".join(unknown_actions)]}
    if role == "human":
        return {"status": "unknown", "reasons": ["human-authority-defers-to-existing-permissions"]}
    return {"status": "ok", "reasons": []}
