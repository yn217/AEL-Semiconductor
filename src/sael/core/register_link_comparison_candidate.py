"""37 §8.4 read-only comparison over the existing register-map view.

Source adapters supply explicit, version-pinned attributes. Missing data and
unresolved links remain unknown. Mirror values are never treated as actuals.
"""
from .register_map_view import LINK_KINDS


def compare_register_links(view, sources, *, snapshot, profile):
    if not isinstance(view, dict) or not isinstance(sources, dict):
        return {"status": "invalid", "registers": {}}
    if (not snapshot or not profile or view.get("status") != "ok" or
            (view.get("snapshot"), view.get("profile")) != (snapshot, profile)):
        return {"status": "scope_mismatch", "registers": {}}
    output = {}
    for rid, reg in view.get("registers", {}).items():
        expected = {"widthBits": reg.get("widthBits")}
        for field in reg.get("fields", []):
            name = field.get("name")
            if not isinstance(name, str) or not name:
                continue
            prefix = "fields." + name + "."
            for key in ("lsb", "msb", "access"):
                value = field.get(key)
                if value is not None and value != "unknown":
                    expected[prefix + key] = value
            reset = field.get("reset") or {}
            if reset.get("known") == "full":
                expected[prefix + "reset"] = reset.get("value")
        links = {}
        for kind in LINK_KINDS:
            refs = {ref: set(expected) for ref in (reg.get("links", {}).get(kind) or {}).get("refs", [])}
            for field in reg.get("fields", []):
                name = field.get("name")
                if not isinstance(name, str):
                    continue
                field_refs = (field.get("links") or {}).get(kind, [])
                if isinstance(field_refs, list):
                    for ref in field_refs:
                        if isinstance(ref, str) and ref:
                            refs.setdefault(ref, set()).update(k for k in expected if k.startswith("fields." + name + "."))
            entries = []
            for ref, keys in sorted(refs.items()):
                source_table = sources.get(kind)
                source = source_table.get(ref) if isinstance(source_table, dict) else None
                if not isinstance(source, dict) or (source.get("snapshot"), source.get("profile")) != (snapshot, profile):
                    entries.append(dict(ref=ref, status="unknown", reason="source missing or scope differs"))
                    continue
                attributes = source.get("attributes")
                if not isinstance(attributes, dict):
                    attributes = {}
                checks = {}
                for key in sorted(keys):
                    value = expected[key]
                    actual = attributes.get(key)
                    if value is None or actual is None:
                        checks[key] = "unknown"
                    else:
                        checks[key] = "match" if type(actual) is type(value) and actual == value else "mismatch"
                states = set(checks.values())
                state = "mismatch" if "mismatch" in states else "unknown" if not states or "unknown" in states else "match"
                entries.append(dict(ref=ref, status=state, checks=checks))
            links[kind] = entries or [dict(status="unknown", reason="no linked source")]
        output[rid] = links
    return {"status": "ok", "registers": output, "approved": False}
