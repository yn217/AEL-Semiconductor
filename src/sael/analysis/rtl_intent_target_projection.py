"""Project existing RTL evidence into the docs/84 §7.1 candidate contract.

Syntax facts remain syntax facts even when a separate elaboration is available.
An IR target is built only from a version-bound, resolved instance in the IR.
"""
from collections.abc import Mapping
import hashlib
import json

from rtl_intent_extraction import SCOPE_KEYS, check_candidate, check_target


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def _scope(values=None):
    values = values or {}
    result = {key: values.get(key, "unknown") for key in SCOPE_KEYS}
    if any(v not in ("absent", "present", "unknown") for v in result.values()):
        raise ValueError("invalid covered scope")
    return result


def target_from_ir(ir, instance_id, *, snapshot_id, profile_id, ir_ref, process_id=None, covered_scope=None):
    """Use the published 89 IR snapshot. Missing/foreign nodes never become targets."""
    data = ir.data if hasattr(ir, "data") else ir
    if not isinstance(data, Mapping) or (data.get("snapshotId"), data.get("profileId")) != (snapshot_id, profile_id):
        raise ValueError("IR snapshot or profile mismatch")
    nodes = data.get("nodes", {})
    instance = nodes.get(instance_id, {})
    if instance.get("kind") != "Instance" or instance.get("layer") != "elaborated":
        raise ValueError("resolved elaborated instance required")
    owner = instance.get("definitionRef")
    if not owner or nodes.get(owner, {}).get("kind") != "DesignUnit":
        raise ValueError("instance definition unresolved")
    if process_id is not None:
        process = nodes.get(process_id, {})
        if process.get("kind") != "Process" or process.get("ownerRef") != owner:
            raise ValueError("process does not belong to instance definition")
    shared_definition = sum(n.get("kind") == "Instance" and n.get("definitionRef") == owner
                            for n in nodes.values()) > 1
    symbols = []
    for node in nodes.values():
        if node.get("kind") not in ("Port", "Signal") or node.get("ownerRef") != owner:
            continue
        typ = nodes.get(node.get("typeRef"), {})
        raw = typ.get("width")
        if (not shared_definition and node.get("layer") == "elaborated"
                and typ.get("layer") == "elaborated" and typ.get("widthState") == "known"
                and not isinstance(raw, bool) and str(raw).isdigit() and int(raw) > 0):
            width, source = int(raw), "elaborated"
        else:
            width, source = None, "unknown"
        symbols.append(dict(name=node["name"], width=width, widthSource=source))
    target = dict(kind="rtl_extraction_target", snapshotId=snapshot_id, profileId=profile_id,
                  instanceRef=instance_id, processRef=process_id, symbolRefs=sorted(symbols, key=lambda s: s["name"]),
                  parseLevel="elaborated", elaboratedIrRef=ir_ref, coveredScope=_scope(covered_scope))
    problems = check_target(target)
    if problems:
        raise ValueError("; ".join(problems))
    return target


def target_from_syntax(target, candidates):
    """Project an existing L1 module result without inferring instance or widths."""
    scope = _scope()
    covered = target.get("coveredScope", {})
    if any(u.get("kind") == "unexpanded_generate" for u in covered.get("uncovered", [])):
        scope["unexpandedGenerate"] = "present"
    if any(c.get("role") == "side_effect" and any(not e.startswith("$") for e in c.get("effectRefs", []))
           for c in candidates):
        scope["dynamicCall"] = "present"
    names = {n for c in candidates for field in ("readRefs", "writeRefs") for n in c.get(field, [])}
    result = dict(kind="rtl_extraction_target", snapshotId=target["snapshotId"], profileId=target["profileId"],
                  instanceRef=None, processRef=None, symbolRefs=[
                      dict(name=n, width=None, widthSource="unknown") for n in sorted(names)],
                  parseLevel="L1-partial", coveredScope=scope)
    problems = check_target(result)
    if problems:
        raise ValueError("; ".join(problems))
    return result


def target_from_elaboration(item, syntax_target, candidates, *, ir_ref):
    """Bind syntax observations to the frontend's resolved instance and port widths.

    Internal symbols remain unknown unless the frontend supplied their types.
    The frontend result digest identifies the elaborated hierarchy evidence.
    """
    if not isinstance(item.get("path"), str) or not item["path"] or not ir_ref:
        raise ValueError("resolved instance and elaboration evidence required")
    result = target_from_syntax(syntax_target, candidates)
    widths = {}
    for port in item.get("ports", []):
        name, width = port.get("name"), (port.get("width") or {}).get("resolved")
        if not isinstance(name, str) or not name or name in widths:
            raise ValueError("invalid or duplicate elaborated port")
        widths[name] = width if type(width) is int and width > 0 else None
    names = {s["name"] for s in result["symbolRefs"]} | set(widths)
    result.update(instanceRef=item["path"], parseLevel="elaborated", elaboratedIrRef=ir_ref,
                  symbolRefs=[dict(name=n, width=widths.get(n),
                                   widthSource="elaborated" if widths.get(n) else "unknown") for n in sorted(names)])
    problems = check_target(result)
    if problems:
        raise ValueError("; ".join(problems))
    return result


def candidate_from_syntax(candidate, target, *, artifact_id, source_text):
    """Bind parser byte spans to the supplied artifact bytes; never infer requirements."""
    raw = source_text.encode("utf-8")
    spans = []
    for span in candidate.get("sourceSpans", []):
        start, end = span.get("startByte"), span.get("endByte")
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(raw):
            raise ValueError("source span outside artifact")
        spans.append(dict(artifactId=artifact_id, snapshotId=target["snapshotId"],
                          byteStart=start, byteEnd=end, contentDigest=hashlib.sha256(raw[start:end]).hexdigest()))
    timing = candidate.get("timing", {})
    limitations = list(candidate.get("limitations", []))
    limitations.append("syntax-only observation")
    limitations.extend("scope " + key + ": " + value for key, value in target["coveredScope"].items()
                       if value != "absent")
    result = dict(kind="implemented_behavior_candidate", id="rtl:" + _digest(
                      [target["snapshotId"], target["profileId"], target.get("instanceRef"),
                       target.get("processRef"), artifact_id, candidate["id"]]),
                  origin="rtl_observation", guardRefs=[g["id"] for g in candidate.get("guardRefs", [])],
                  readRefs=list(candidate.get("readRefs", [])), writeRefs=list(candidate.get("writeRefs", [])),
                  effectRefs=list(candidate.get("effectRefs", [])),
                  timing=("sequential_nba" if timing.get("assignment") == "nba" else
                          "combinational" if timing.get("kind") == "combinational"
                          and timing.get("assignment") != "nba_in_non_sequential" else "unknown"),
                  sourceSpans=spans, parseQuality="syntax_only", limitations=list(dict.fromkeys(limitations)),
                  matchedRequirementRefs=[])
    problems = check_candidate(result, target)
    if problems:
        raise ValueError("; ".join(problems))
    return result
