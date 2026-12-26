"""Read-only, version-pinned view of recorded wait models."""
import json
from pathlib import Path

from wait_cycles import analyze


def model_view(data, *, snapshot, profile, artifact, digest):
    """Analyze an explicitly registered local model under its indexed identity."""
    if not isinstance(data, dict):
        raise ValueError("Wait model must be an object")
    nodes, clauses = data.get("nodes"), data.get("clauses")
    if not isinstance(nodes, list) or not isinstance(clauses, list):
        raise ValueError("Wait model requires nodes and clauses")
    if len(nodes) > 2000 or len(clauses) > 5000:
        raise ValueError("Wait model exceeds view limits")
    alternatives = 0
    for clause in clauses:
        if not isinstance(clause, dict):
            raise ValueError("Wait clause must be an object")
        choices = clause.get("alternatives")
        if choices is not None and (not isinstance(choices, list) or
                                    any(not isinstance(choice, list) for choice in choices)):
            raise ValueError("Wait alternatives must be lists")
        alternatives += sum(len(choice) for choice in choices or [])
    if alternatives > 20000:
        raise ValueError("Wait model exceeds edge limit")
    analysis = analyze(data)
    return dict(status="ok", fixtureId=None, snapshot=snapshot, profile=profile,
                provenance=f"Registered artifact {artifact} · {digest}",
                scenarios=[dict(id=artifact, nodes=nodes, clauses=clauses, analysis=analysis)])


def read_model(source, *, snapshot, profile, artifact):
    if source.stamp[2] > 1024 * 1024:
        raise ValueError("Wait model exceeds 1 MiB view limit")
    with source.path.open("rb") as stream:
        source.check(stream)
        raw = stream.read(1024 * 1024 + 1)
        source.check(stream)
    if len(raw) > 1024 * 1024:
        raise ValueError("Wait model exceeds 1 MiB view limit")
    return model_view(json.loads(raw), snapshot=snapshot, profile=profile,
                      artifact=artifact, digest=source.hash)


def view_for(root, target_profile=None, target_snapshot=None):
    try:
        data = json.loads((Path(root) / "fixture.json").read_text(encoding="utf8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("snapshot") or not data.get("profile"):
        return None
    meta = {key: data.get(key) for key in ("fixtureId", "snapshot", "profile", "provenance")}
    for key, target in (("profile", target_profile), ("snapshot", target_snapshot)):
        if target is not None and target != data[key]:
            return dict(meta, status=key + "_mismatch", scenarios=[])
    scenarios = []
    for model in data.get("scenarios", []):
        scenarios.append(dict(id=model["id"], nodes=model.get("nodes", []),
                              clauses=model.get("clauses", []), analysis=analyze(model)))
    return dict(meta, status="ok", scenarios=scenarios)
