"""Version-bound, resumable extraction over supplied RTL sources."""
import hashlib
import itertools
import json
import re

import elaboration


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def _width(port_type):
    # Only scalar and one-dimensional packed logic from the elaborated IR.
    m = re.fullmatch(r"(?:logic|bit|reg)(?: signed)?(?:\[(\d+):(\d+)\])?", port_type)
    return (abs(int(m[1]) - int(m[2])) + 1 if m[1] else 1) if m else None


def _compare(candidate, spec, snapshot_id, profile_id):
    import rtl_intent_extraction as rtl
    if not spec:
        return "no_spec_found"
    if isinstance(spec, dict):
        if not (spec.get("approved") is True and spec.get("evidenceRef") and spec.get("text")
                and spec.get("snapshotId") == snapshot_id and spec.get("profileId") == profile_id):
            return "unknown"
        spec = spec["text"]
    if not isinstance(spec, str):
        return "unknown"
    # "only when" is a necessary condition. This limited reader accepts an
    # explicit Boolean expression in backticks and checks implication.
    m = re.search(r"only when[^\n]*?`([^`]+)`", spec, re.I)
    if not m or not re.search(r"accept|write", spec, re.I):
        return "unknown"
    value = candidate.get("assignedValue")
    if not value or not any("accept" in s.lower() for s in candidate["writeRefs"]):
        return "no_spec_found"
    expected = m[1]
    names = (rtl.free_names(value), rtl.free_names(expected))
    if any(n is None for n in names):
        return "unknown"
    variables = sorted(set(names[0]) | set(names[1]))
    if len(variables) > rtl.MAX_TRUTH_TABLE_SIGNALS:
        return "unknown"
    for bits in itertools.product((0, 1), repeat=len(variables)):
        env = dict(zip(variables, bits))
        a = rtl.evaluate(value, env, strict_bool=True)
        b = rtl.evaluate(expected, env, strict_bool=True)
        if a is None or b is None:
            return "unknown"
        if a and not b:
            return "diff_candidate"
    return "matches_candidate"


def extract_sources(sources, snapshot_id, profile_id, *, spec=None, budget=None, resume=None):
    import rtl_intent_extraction as rtl
    if not snapshot_id or not profile_id:
        raise ValueError("snapshot_id and profile_id are required")
    if not all(isinstance(p, str) and isinstance(t, str) for p, t in sources.items()):
        raise ValueError("sources must map paths to text")
    if budget is not None and (type(budget) is not int or budget < 0):
        raise ValueError("budget must be a nonnegative integer")
    identity = _digest([snapshot_id, profile_id, sources, spec])
    if resume is not None and resume.get("digest") != identity:
        raise ValueError("cursor belongs to a different snapshot, profile, source or specification")
    parsed = {}
    for path, text in sorted(sources.items()):
        parsed[path] = rtl._extract_text(text, snapshot_id=snapshot_id, profile_id=profile_id)
    definitions = {}
    limitations = []
    for path, result in parsed.items():
        for t in result["targets"]:
            name = t["module"]
            if name in definitions:
                raise ValueError("ambiguous module definition: " + name)
            definitions[name] = path
        limitations.extend(result["diagnostics"])
        for target in result["targets"]:
            limitations.extend(target["limitations"])
    config = dict(sources=[dict(id=p, path=p, text=t) for p, t in sorted(sources.items())],
                  tops=[], defines={}, parameters={}, includes=[], includeDirs=[], hasIncludes=False)
    try:
        ir = elaboration.compile_profile(config)
    except (ValueError, RuntimeError, ImportError) as exc:
        ir = dict(status="error", diagnostics=str(exc))
    instances = []
    if ir.get("status") == "elaborated":
        for item in ir["items"]:
            if item["module"] in definitions:
                instances.append((item["path"], item["module"], item))
    if not instances:
        limitations.append("elaboration unavailable; syntax-only scope")
        instances = [(None, name, {}) for name in sorted(definitions)]
    for result in parsed.values():
        for target in result["targets"]:
            for inst in target["coveredScope"]["instances"]:
                if inst["module"] not in definitions:
                    limitations.append("blackbox: " + inst["module"])
    targets, candidates = [], []
    for instance, module, item in instances:
        path = definitions[module]
        key = _digest([snapshot_id, profile_id, path, module, instance])
        targets.append(dict(key=key, path=path, module=module, instanceRef=instance, state="pending"))
        targets[-1]["_item"] = item
    targets.sort(key=lambda t: t["key"])
    done = set((resume or {}).get("done", []))
    keys = {t["key"] for t in targets}
    if not done <= keys:
        raise ValueError("cursor has unknown targets")
    remaining = budget
    for target in targets:
        item = target.pop("_item")
        key = target["key"]
        if key not in done and (remaining is None or remaining > 0):
            done.add(key)
            if remaining is not None:
                remaining -= 1
        if key not in done:
            continue
        target["state"] = "done"
        path, module, instance = target["path"], target["module"], target["instanceRef"]
        ports = {p["name"]: _width(p["type"]) for p in item.get("ports", [])}
        for original in parsed[path]["candidates"]:
            if original["module"] != module:
                continue
            c = dict(original, id=_digest([key, original["id"]]), instanceRef=instance or "",
                     approval="candidate", adopted=False)
            c["timing"] = {"sequential": "nba", "combinational": "comb"}.get(original["timing"]["kind"], "unknown")
            writes = original["writeRefs"]
            c["width"] = ports.get(writes[0]) if len(writes) == 1 and instance else None
            c["sourceSpans"] = [dict(s, path=path, start=s["startByte"], end=s["endByte"],
                                     snapshotId=snapshot_id, sourceDigest=_digest(sources[path]))
                                for s in original["sourceSpans"]]
            c["comparison"] = _compare(c, spec, snapshot_id, profile_id)
            c["specEvidenceStatus"] = ("approved" if isinstance(spec, dict) and spec.get("approved") is True
                                       and spec.get("evidenceRef") and spec.get("snapshotId") == snapshot_id
                                       and spec.get("profileId") == profile_id else
                                       "unverified_supplied_text" if isinstance(spec, str) else "unavailable")
            candidates.append(c)
    partial = len(done) != len(targets)
    return dict(targets=targets, candidates=candidates, status="partial" if partial else "complete",
                coverage="partial" if partial or limitations or ir.get("status") != "elaborated" else "complete",
                limitations=sorted(set(limitations)), specModified=False,
                cursor=dict(digest=identity, done=sorted(done)) if partial else None)


def validate_evidence(candidate, sources, snapshot_id):
    errors = []
    spans = candidate.get("sourceSpans", [])
    if not spans:
        errors.append("missing source spans")
    for span in spans:
        path = span.get("path")
        if path not in sources or span.get("snapshotId") != snapshot_id:
            errors.append("missing source or snapshot mismatch")
            continue
        text = sources[path]
        start, end = span.get("start"), span.get("end")
        if (span.get("sourceDigest") != _digest(text) or type(start) is not int or type(end) is not int
                or not 0 <= start < end <= len(text.encode("utf8"))):
            errors.append("source changed or invalid span")
    return dict(accepted=not errors, errors=errors)
