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
        models = document.get("models", [])
        for section, fields in (("lineStates", ("agentRef", "stateRef", "owner", "sharers", "transientRefs")),
                                ("operations", ("requesterRef",))):
            for i, item in enumerate(document.get(section, [])):
                path = f"$.{section}[{i}]"
                instance = item.get("instancePath")
                local = [m for m in models if instance and m.get("instancePath") == instance]
                if not local:
                    unknown.extend(f"{path}.{field}" for field in fields
                                   if item.get(field) not in (None, "unknown", []))
                    continue
                allowed = {
                    "agentRef": {a for m in local for a in m["agentRefs"]},
                    "stateRef": {s["id"] for m in local for s in m["stateRefs"]},
                    "owner": {a for m in local for a in m["agentRefs"]},
                    "sharers": {a for m in local for a in m["agentRefs"]},
                    "transientRefs": {t for m in local if isinstance(m["transientStates"], list)
                                      for t in m["transientStates"]},
                    "requesterRef": {a for m in local for a in m["agentRefs"]},
                }
                for field in fields:
                    value = item.get(field)
                    refs = value if isinstance(value, list) else [value]
                    for ref in refs:
                        if ref in (None, "unknown") or ref in allowed[field]:
                            continue
                        if field == "transientRefs" and any(m["transientStates"] == "unknown" for m in local):
                            unknown.append(f"{path}.{field}")
                        else:
                            errors.append(f"{path}.{field}: {ref!r} outside instance {instance!r}")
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
