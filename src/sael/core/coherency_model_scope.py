"""Scope-aware loading of the docs/52 §9.1 candidate document."""
from copy import deepcopy

from sael.source.model_loader import load_coherency_candidate


def load_scoped_coherency(document, *, snapshot, profile, anchors=None, instances=None):
    """Resolve catalog IDs only in the requested snapshot and profile.

    Catalog entries have id, snapshotId and profileId. Missing catalogs
    leave references unchecked. Loading never grants approval.
    """
    if not all(isinstance(v, str) and v.strip() for v in (snapshot, profile)):
        return dict(status="unknown", document=None, errors=[], unknown=["scope"])
    if not isinstance(document, dict) or (document.get("snapshotId"), document.get("profileId")) != (snapshot, profile):
        return dict(status="invalid", document=None, errors=["document scope mismatch"], unknown=[])
    errors, unknown, ids = [], [], {}
    for name, entries in (("anchors", anchors), ("instances", instances)):
        if entries is None:
            ids[name] = None
            unknown.append(name + ": unchecked")
            continue
        if not isinstance(entries, list):
            errors.append(name + ": invalid catalog")
            ids[name] = set()
            continue
        found = set()
        for entry in entries:
            if not isinstance(entry, dict) or (entry.get("snapshotId"), entry.get("profileId")) != (snapshot, profile):
                continue
            key = entry.get("id")
            if not isinstance(key, str) or not key:
                errors.append(name + ": invalid id")
            elif key in found:
                errors.append(name + ": duplicate id " + key)
            else:
                found.add(key)
        ids[name] = found
    result = load_coherency_candidate(document, known_instance_ids=ids["instances"], known_anchor_ids=ids["anchors"])
    errors.extend(result["errors"])
    unknown.extend(result["unknown"])
    if result["ok"]:
        for i, model in enumerate(document.get("models", [])):
            for j, state in enumerate(model["stateRefs"]):
                if state["permission"] == "unknown":
                    unknown.append(f"$.models[{i}].stateRefs[{j}].permission")
        for i, litmus in enumerate(document.get("litmus", [])):
            for j, barrier in enumerate(litmus.get("barriers", [])):
                for field in ("kind", "targets", "observationOrder"):
                    if barrier[field] == "unknown":
                        unknown.append(f"$.litmus[{i}].barriers[{j}].{field}")
    return dict(status="invalid" if errors else "unknown" if unknown else "candidate",
                document=None if errors else deepcopy(document), errors=errors, unknown=unknown)
