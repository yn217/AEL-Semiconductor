"""Versioned IP release compatibility check (EXT-120 candidate, additive).

Pure comparison of two release descriptors. Never replaces or approves anything;
non-comparable inputs yield "unknown" rather than "compatible".
"""
import hashlib
import json

SCHEMA = "ip-compat-check/v0"
AXES = ("ports", "parameters", "domains")
_PORT_FIELDS = ("direction", "width", "type")


def release_digest(release):
    body = json.dumps(release, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return "sha256:" + hashlib.sha256(body.encode("utf-8")).hexdigest()


def _by_name(items, label):
    out = {}
    for item in items or []:
        name = item.get("name") if isinstance(item, dict) else None
        if not isinstance(name, str) or not name or name in out:
            raise ValueError(f"invalid or duplicate {label} name: {name!r}")
        out[name] = item
    return out


def _check_release(release):
    if not isinstance(release, dict):
        raise ValueError("release must be an object")
    for key in ("ipId", "releaseId"):
        if not isinstance(release.get(key), str) or not release[key]:
            raise ValueError(f"release.{key} is required")


def _diff(old, new, fields):
    diffs = []
    for name in sorted(old.keys() | new.keys()):
        a, b = old.get(name), new.get(name)
        if a is None or b is None:
            diffs.append({"name": name, "change": "added" if a is None else "removed",
                          "old": a, "new": b})
            continue
        changed = {f: {"old": a.get(f), "new": b.get(f)}
                   for f in fields if a.get(f) != b.get(f)}
        if changed:
            diffs.append({"name": name, "change": "changed", "fields": changed})
    return diffs


def _breaking(diff):
    if diff["change"] != "added":
        return True
    port = diff["new"]
    return port.get("direction") == "input" and port.get("required", True) is not False


def compare_releases(old, new):
    """Compare two descriptors {ipId, releaseId, ports, parameters, domains}.

    status is incompatible_candidate / compatible_scoped / unknown.
    compatible_scoped covers only the compared axes and is not approval.
    """
    _check_release(old)
    _check_release(new)
    report = {"schema": SCHEMA, "ipId": [old["ipId"], new["ipId"]],
              "oldRelease": {"releaseId": old["releaseId"], "digest": release_digest(old)},
              "newRelease": {"releaseId": new["releaseId"], "digest": release_digest(new)},
              "autoReplace": False, "approved": False, "axes": {}, "reasons": []}
    if old["ipId"] != new["ipId"]:
        report["status"] = "unknown"
        report["reasons"].append("ipId differs; releases are not comparable")
        return report
    if (old["releaseId"] == new["releaseId"]
            and report["oldRelease"]["digest"] != report["newRelease"]["digest"]):
        report["status"] = "incompatible_candidate"
        report["reasons"].append("same releaseId with different content (immutable release violated)")
        return report

    missing = [a for a in AXES if a not in old or a not in new]
    ports = _diff(_by_name(old.get("ports"), "port"), _by_name(new.get("ports"), "port"), _PORT_FIELDS)
    params = _diff(_by_name(old.get("parameters"), "parameter"),
                   _by_name(new.get("parameters"), "parameter"), ("default", "type"))
    domains = _diff(_by_name(old.get("domains"), "domain"),
                    _by_name(new.get("domains"), "domain"), ("kind", "clock", "reset"))
    report["axes"] = {"ports": ports, "parameters": params, "domains": domains}

    if "ports" in missing:
        ports = []
    if "domains" in missing:
        domains = []
    report["axes"] = {"ports": ports, "parameters": params, "domains": domains}
    breaking = any(_breaking(d) for d in ports) or any(d["change"] != "added" for d in domains)
    param_changes = [d for d in params if d["change"] != "added"]
    if breaking:
        report["status"] = "incompatible_candidate"
        report["reasons"].append("port/domain removed, changed, or new required input")
    elif missing:
        report["status"] = "unknown"
        report["reasons"].append("axes not provided: " + ", ".join(missing))
    elif param_changes:
        report["status"] = "unknown"
        report["reasons"].append("parameter default/type changed; consumer bindings must be re-checked")
    else:
        report["status"] = "compatible_scoped"
        report["reasons"].append("no breaking differences on ports/parameters/domains; protocol, "
                                 "timing, address map, and evidence not compared")
    return report
