"""Version-bound, resumable extraction over supplied RTL sources."""
import hashlib
import json
import re

import elaboration


def _digest(value):
    # Preserve the canonical digest while avoiding a second serialized copy of
    # the entire source tree. JSONEncoder streams container members.
    encoder = json.JSONEncoder(sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    digest = hashlib.sha256()
    for chunk in encoder.iterencode(value):
        digest.update(chunk.encode("utf-8"))
    return digest.hexdigest()


def _width(port_type):
    # Only scalar and one-dimensional packed logic from the elaborated IR.
    m = re.fullmatch(r"(?:logic|bit|reg)(?: signed)?(?:\[(\d+):(\d+)\])?", port_type)
    return (abs(int(m[1]) - int(m[2])) + 1 if m[1] else 1) if m else None


def _compare(candidate, spec, snapshot_id, profile_id):
    from .rtl_intent_comparison import compare_candidate
    return compare_candidate(candidate, spec, snapshot_id, profile_id)["result"]


def extract_sources(sources, snapshot_id, profile_id, *, spec=None, budget=None, resume=None):
    import rtl_intent_extraction as rtl
    from sael.analysis.rtl_intent_target_projection import (
        target_from_syntax, target_from_elaboration, candidate_from_syntax)
    if not snapshot_id or not profile_id:
        raise ValueError("snapshot_id and profile_id are required")
    if not all(isinstance(p, str) and isinstance(t, str) for p, t in sources.items()):
        raise ValueError("sources must map paths to text")
    if budget is not None and (type(budget) is not int or budget < 0):
        raise ValueError("budget must be a nonnegative integer")
    identity = _digest([snapshot_id, profile_id, sources, spec])
    source_digests = {path: _digest(text) for path, text in sources.items()}
    source_bytes = {}
    if resume is not None and resume.get("digest") != identity:
        raise ValueError("cursor belongs to a different snapshot, profile, source or specification")
    parsed = {}
    for path, text in sorted(sources.items()):
        parsed[path] = rtl._extract_text(text, snapshot_id=snapshot_id, profile_id=profile_id)
    definitions = {}
    syntax_targets = {}
    syntax_candidates = {}
    limitations = []
    for path, result in parsed.items():
        for t in result["targets"]:
            name = t["module"]
            if name in definitions:
                raise ValueError("ambiguous module definition: " + name)
            definitions[name] = path
            syntax_targets[path, name] = t
        for candidate in result["candidates"]:
            syntax_candidates.setdefault((path, candidate["module"]), []).append(candidate)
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
    targets, candidates, artifact_refs = [], [], {}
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
    instance_syntax = {}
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
        syntax_target = syntax_targets[path, module]
        originals = syntax_candidates.get((path, module), [])
        if path not in source_bytes:
            source_bytes[path] = sources[path].encode("utf-8")
        if instance and item.get("parameters"):
            params = {name: rtl.evaluate(value) for name, value in item["parameters"].items()
                      if isinstance(value, str)}
            known = {name: value for name, value in params.items() if value is not None}
            cache_key = (path, module, tuple(sorted(known.items())))
            if cache_key not in instance_syntax:
                instance_syntax[cache_key] = rtl._extract_text(sources[path], snapshot_id=snapshot_id,
                    profile_id=profile_id, module=module, parameters=known)
            instance_result = instance_syntax[cache_key]
            if instance_result["targets"]:
                syntax_target = instance_result["targets"][0]
                originals = [c for c in instance_result["candidates"] if c["module"] == module]
            unknown = set(item["parameters"]) - set(known)
            if unknown:
                originals = [dict(c, composedGuard=dict(c["composedGuard"], evaluation="unknown"),
                                  limitations=c["limitations"] + ["instance parameter value unresolved"])
                             if unknown.intersection(c["parameterRefs"]) else c for c in originals]
        artifact_ref = "src:" + _digest(path)
        artifact_refs[artifact_ref] = path
        try:
            if instance and ir.get("status") == "elaborated" and ir.get("normalizedDigest"):
                target["extractionTarget"] = target_from_elaboration(item, syntax_target, originals,
                    ir_ref="elab:" + ir["normalizedDigest"])
            else:
                target["extractionTarget"] = target_from_syntax(syntax_target, originals)
            target["sourceArtifactRef"] = artifact_ref
        except ValueError as exc:
            limitations.append("target projection unavailable: " + str(exc))
        # The elaborated instance supplies its own resolved widths.
        ports = {p["name"]: p.get("width", {}).get("resolved") for p in item.get("ports", [])}
        for original in originals:
            if original["module"] != module:
                continue
            c = dict(original, id=_digest([key, original["id"]]), instanceRef=instance or "",
                     snapshotId=snapshot_id, profileId=profile_id,
                     approval="candidate", adopted=False)
            timing = original["timing"]
            c["timing"] = ("nba" if timing.get("kind") == "sequential" and timing.get("assignment") == "nba"
                           else "comb" if timing.get("kind") == "combinational" else "unknown")
            writes = original["writeRefs"]
            width = ports.get(writes[0]) if len(writes) == 1 and instance else None
            c["width"] = width if type(width) is int and width > 0 else None
            c["sourceSpans"] = [dict(s, path=path, start=s["startByte"], end=s["endByte"],
                                     snapshotId=snapshot_id, sourceDigest=source_digests[path],
                                     contentDigest=hashlib.sha256(source_bytes[path][s["startByte"]:s["endByte"]]).hexdigest())
                                for s in original["sourceSpans"]]
            from .rtl_intent_comparison import compare_candidate
            c["comparisonEvidence"] = compare_candidate(c, spec, snapshot_id, profile_id)
            c["comparison"] = c["comparisonEvidence"]["result"]
            if "extractionTarget" in target:
                try:
                    c["behaviorCandidate"] = candidate_from_syntax(
                        original, target["extractionTarget"], artifact_id=artifact_ref, source_text=sources[path])
                except ValueError as exc:
                    limitations.append("candidate projection unavailable: " + str(exc))
            c["specEvidenceStatus"] = ("approved" if isinstance(spec, dict) and spec.get("approved") is True
                                       and spec.get("evidenceRef") and spec.get("snapshotId") == snapshot_id
                                       and spec.get("profileId") == profile_id else
                                       "unverified_supplied_text" if isinstance(spec, str) else "unavailable")
            candidates.append(c)
    partial = len(done) != len(targets)
    return dict(targets=targets, candidates=candidates, artifactRefs=artifact_refs, status="partial" if partial else "complete",
                coverage="partial" if partial or limitations or ir.get("status") != "elaborated" else "complete",
                limitations=sorted(set(limitations)), specModified=False,
                cursor=dict(digest=identity, done=sorted(done)) if partial else None)


def validate_evidence(candidate, sources, snapshot_id, *, profile_id=None):
    errors = []
    if not isinstance(candidate, dict) or not isinstance(sources, dict):
        return dict(accepted=False, errors=["invalid candidate or sources"])
    if candidate.get("snapshotId", snapshot_id) != snapshot_id:
        errors.append("candidate snapshot mismatch")
    if profile_id is not None and candidate.get("profileId") != profile_id:
        errors.append("candidate profile mismatch")
    source_cache = {}
    spans = candidate.get("sourceSpans", [])
    if not isinstance(spans, list) or not spans or any(not isinstance(s, dict) for s in spans):
        return dict(accepted=False, errors=errors + ["missing or invalid source spans"])
    for span in spans:
        path = span.get("path")
        if not isinstance(path, str) or not isinstance(sources.get(path), str) or span.get("snapshotId") != snapshot_id:
            errors.append("missing source or snapshot mismatch")
            continue
        text = sources[path]
        if path not in source_cache:
            source_cache[path] = (_digest(text), text.encode("utf-8"))
        digest, raw = source_cache[path]
        start, end = span.get("start"), span.get("end")
        if (span.get("sourceDigest") != digest or type(start) is not int or type(end) is not int
                or not 0 <= start < end <= len(raw)):
            errors.append("source changed or invalid span")
        elif span.get("contentDigest") != hashlib.sha256(raw[start:end]).hexdigest():
            errors.append("source span content changed")
    guards = candidate.get("guardRefs", [])
    if not isinstance(guards, list):
        errors.append("invalid guard references")
        guards = []
    for guard in guards:
        if not isinstance(guard, dict) or not guard.get("span"):
            errors.append("guard span missing")
            continue
        span = guard["span"]
        if not isinstance(span, dict):
            errors.append("invalid guard span")
            continue
        if not any(s.get("role") == "guard" and s.get("guardId") == guard.get("id") and
                   s.get("startByte") == span.get("startByte") and s.get("endByte") == span.get("endByte")
                   for s in spans):
            errors.append("guard source span missing")
        selector = guard.get("selectorSpan")
        if selector and (not isinstance(selector, dict) or not any(
                s.get("role") == "guard_selector" and s.get("guardId") == guard.get("id") and
                s.get("startByte") == selector.get("startByte") and s.get("endByte") == selector.get("endByte")
                for s in spans)):
            errors.append("guard selector source span missing")
    return dict(accepted=not errors, errors=errors)
