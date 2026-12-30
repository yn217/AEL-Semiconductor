"""Versioned IP release compatibility check (EXT-120 candidate, additive).

Pure comparison of two release descriptors. Never replaces or approves anything;
non-comparable inputs yield "unknown" rather than "compatible".
"""
import hashlib
import json

SCHEMA = "ip-compat-check/v0"
AXES = ("ports", "parameters", "domains")
_PORT_FIELDS = ("direction", "width", "type")
NOT_COMPARED_AXES = ("protocol", "addressMap", "ordering", "latency", "capacity", "error", "power", "fwAbi")


def describe_release(model, module, release_id, ip_id=None, domains=None):
    """Build a release descriptor from a loaded model's RTL.

    Domains are never inferred from RTL; without caller-declared domains the axis is omitted
    and the comparison reports unknown.
    """
    from hierarchy import module_interface
    info = module_interface(model, module)
    if info["status"] != "available":
        raise ValueError(f"module {module!r} not readable: {info['status']}"
                         + (f" ({info['reason']})" if info.get("reason") else ""))
    release = {"ipId": ip_id or module, "releaseId": release_id,
               "rtlContentHash": model.sources[info["artifactId"]].hash,
               "ports": info["ports"], "parameters": info["parameters"]}
    if domains is not None:
        release["domains"] = domains
    return release


def compare_projects(old_model, new_model, module, old_release, new_release, ip_id=None,
                     old_domains=None, new_domains=None):
    old = describe_release(old_model, module, old_release, ip_id, old_domains)
    new = describe_release(new_model, module, new_release, ip_id, new_domains)
    return compare_releases(old, new)


def render_text(report):
    lines = [f"ip {report['ipId'][0]} -> {report['ipId'][1]}: {report['oldRelease']['releaseId']} -> "
             f"{report['newRelease']['releaseId']}",
             f"status: {report['status']} (scoped; autoReplace={report['autoReplace']}, "
             f"approved={report['approved']})"]
    lines += [f"reason: {r}" for r in report["reasons"]]
    if "axisStatus" in report:
        lines.append(f"axes: {json.dumps(report['axisStatus'], sort_keys=True)}; "
                     f"not compared: {', '.join(report['notCompared'])}")
    for axis, diffs in report["axes"].items():
        if axis in report.get("missingAxes", ()):
            lines.append(f"{axis}: not provided (not compared)")
        elif not diffs:
            lines.append(f"{axis}: no difference")
        for d in diffs:
            detail = d.get("fields") or {"old": d.get("old"), "new": d.get("new")}
            lines.append(f"{axis}: {d['name']} {d['change']} {json.dumps(detail, sort_keys=True)}")
    return "\n".join(lines)


def main(argv=None):
    import argparse
    import model_loader
    ap = argparse.ArgumentParser(description="Compare one module across two project versions; display only.")
    ap.add_argument("--old-project", required=True)
    ap.add_argument("--new-project", required=True)
    ap.add_argument("--module", required=True)
    ap.add_argument("--old-release", required=True)
    ap.add_argument("--new-release", required=True)
    ap.add_argument("--ip-id")
    ap.add_argument("--old-domains", help="JSON file with declared domains")
    ap.add_argument("--new-domains", help="JSON file with declared domains")
    ap.add_argument("--format", choices=("text", "json"), default="text")
    ap.add_argument("--record", help="Create a new versioned JSON evidence record; never overwrite")
    args = ap.parse_args(argv)

    def domains(path):
        if path is None:
            return None
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    try:
        report = compare_projects(model_loader.load(args.old_project), model_loader.load(args.new_project),
                                  args.module, args.old_release, args.new_release, args.ip_id,
                                  domains(args.old_domains), domains(args.new_domains))
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=__import__("sys").stderr)
        return 2
    if args.record:
        try:
            write_record(args.record, report)
        except OSError as exc:
            print(f"error: {exc}", file=__import__("sys").stderr)
            return 2
    print(json.dumps(report, indent=2, sort_keys=True) if args.format == "json" else render_text(report))
    return 0


def write_record(path, report):
    """Write immutable-by-convention evidence without replacing an existing file."""
    record = compatibility_record(report)
    with open(path, "x", encoding="utf-8", newline="\n") as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")


def compatibility_record(report):
    """Portable evidence awaiting review; does not modify or replace a release."""
    return {"schema": "ip-compat-record/v1", "report": report,
            "reportDigest": release_digest(report), "reviewStatus": "pending"}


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


def _unresolved(items, axis):
    """Equal unknown values do not establish compatibility."""
    def known(value):
        return value is not None and not (isinstance(value, str) and
                                          value.strip().lower() in ("", "unknown", "unresolved", "?"))

    missing = []
    for item in items:
        fields = {"ports": ("type", "direction", "width"),
                  "parameters": ("type", "default"),
                  "domains": ("kind", "clock", "reset")}[axis]
        invalid = any(not known(item.get(field)) for field in fields)
        if axis == "ports":
            invalid |= item.get("direction") not in ("input", "output", "inout", "ref")
            width = item.get("width")
            invalid |= type(width) is int and width <= 0
        if invalid:
            missing.append(item["name"])
    return missing


def _breaking(diff):
    if diff["change"] != "added":
        return True
    port = diff["new"]
    return port.get("direction") == "input" and port.get("required", True) is not False


def compatibility_scope(report, consumer):
    consumer = consumer or {}
    refs = {key: consumer.get(key) for key in ("consumerProfileRef",)}
    for key in ("assumptionRefs", "obligationRefs"):
        values = consumer.get(key, [])
        if not isinstance(values, list) or not all(isinstance(v, str) and v for v in values):
            raise ValueError(f"{key} must be a list of non-empty strings")
        refs[key] = sorted(values)
    if refs["consumerProfileRef"] is not None and (not isinstance(refs["consumerProfileRef"], str)
                                                   or not refs["consumerProfileRef"]):
        raise ValueError("consumerProfileRef must be a non-empty string")
    scope = {"oldReleaseRef": report["oldRelease"]["digest"], "newReleaseRef": report["newRelease"]["digest"],
             **refs}
    scope["scopeDigest"] = release_digest(scope)
    return scope


def compare_releases(old, new, consumer=None):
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
    report["compatibilityScope"] = compatibility_scope(report, consumer)
    if old["ipId"] != new["ipId"]:
        report["status"] = "unknown"
        report["reasons"].append("ipId differs; releases are not comparable")
        return report
    if (old["releaseId"] == new["releaseId"]
            and report["oldRelease"]["digest"] != report["newRelease"]["digest"]):
        report["status"] = "incompatible_candidate"
        report["reasons"].append("same releaseId with different content (immutable release violated)")
        return report

    missing = [axis for axis in AXES
               if old.get(axis) is None or new.get(axis) is None]
    report["missingAxes"] = missing
    fields = {"ports": _PORT_FIELDS, "parameters": ("default", "type"),
              "domains": ("kind", "clock", "reset")}
    axes = {}
    for axis in AXES:
        if axis in missing:
            axes[axis] = []
            continue
        if not isinstance(old[axis], list) or not isinstance(new[axis], list):
            raise ValueError(f"{axis} must be a list")
        axes[axis] = _diff(_by_name(old[axis], axis), _by_name(new[axis], axis), fields[axis])
    ports, params, domains = (axes[axis] for axis in AXES)
    report["axes"] = axes
    report["notCompared"] = list(NOT_COMPARED_AXES)
    report["consumerChecks"] = {"stimulusAcceptance": "not_run", "observationContract": "not_run"}
    unresolved = sorted({name for axis in AXES if axis not in missing
                         for name in _unresolved(old[axis], axis) + _unresolved(new[axis], axis)})
    breaking = any(_breaking(d) for d in ports) or any(d["change"] != "added" for d in domains)
    param_changes = [d for d in params if d["change"] != "added"]
    if breaking:
        report["status"] = "incompatible_candidate"
        report["reasons"].append("port/domain removed, changed, or new required input")
    elif missing:
        report["status"] = "unknown"
        report["reasons"].append("axes not provided: " + ", ".join(missing))
    elif unresolved:
        report["status"] = "unknown"
        report["reasons"].append("interface fields unresolved; not compared: " + ", ".join(unresolved))
    elif param_changes:
        report["status"] = "unknown"
        report["reasons"].append("parameter default/type changed; consumer bindings must be re-checked")
    elif any(d["change"] == "added" for d in ports):
        report["status"] = "unknown"
        report["reasons"].append("port added; consumer-side confirmation required before compatibility")
    else:
        report["status"] = "compatible_scoped"
        report["reasons"].append("no breaking differences on ports/parameters/domains; protocol, "
                                 "timing, address map, and evidence not compared")
    report["axisStatus"] = {"functional": report["status"], "performance": "not_run", "physical": "not_run"}
    return report


def record_status(record, old, new):
    """not_run without a record; stale once either release's content no longer matches the record."""
    if record is None:
        return "not_run"
    report = record["report"]
    if (report["oldRelease"]["digest"] != release_digest(old)
            or report["newRelease"]["digest"] != release_digest(new)):
        return "stale"
    return report["status"]


if __name__ == "__main__":
    raise SystemExit(main())
