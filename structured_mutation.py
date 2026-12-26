"""SEC-031 span-bound mutation operators for explicitly typed specification artifacts."""
import copy
import re

import spec_mutation as base
from ai_task_planner import digest

# (typed node kind, field, operation). Fields and source spans must be supplied by the
# reviewed artifact. No operation guesses semantics from free prose.
SPECS = [
    ("requirement", "$span", "delete"), ("condition", "terms", "delete"),
    ("condition", "terms", "add"), ("condition", "negated", "invert"),
    ("condition", "operator", "and_or"), ("condition", "operator", "or_and"),
    ("condition", "grouping", "replace"), ("action", "$span", "delete"),
    ("action", "target", "replace"), ("prohibition", "prohibited", "invert"),
    ("exception", "$span", "delete"), ("exception", "scope", "expand"),
    ("exception", "scope", "shrink"), ("priority", "order", "reverse"),
    ("priority", "$span", "delete"), ("exclusion", "$span", "delete"),
    ("concurrent", "$span", "delete"), ("hold", "$span", "delete"),
    ("state", "$span", "delete"), ("transition", "$span", "delete"),
    ("transition", "target", "replace"), ("transition", "guard", "replace"),
    ("boundary", "value", "increment"), ("comparison", "operator", "compare"),
    ("range", "max", "increment"), ("range", "min", "decrement"),
    ("type", "width", "increment"), ("type", "signed", "invert"),
    ("quantity", "unit", "replace"), ("wrap", "$span", "delete"),
    ("reset", "condition", "delete"), ("reset", "polarity", "invert"),
    ("reset", "value", "replace"), ("reset", "release", "replace"),
    ("clock", "domain", "replace"), ("synchronization", "$span", "delete"),
    ("latency", "cycles", "increment"), ("timing", "origin", "replace"),
    ("ordering", "order", "reverse"), ("timeout", "$span", "delete"),
    ("handshake", "condition", "replace"), ("backpressure", "$span", "delete"),
    ("signal", "name", "replace"), ("resource", "name", "replace"),
    ("reference", "$span", "delete"), ("reference", "target", "replace"),
    ("footnote", "$span", "delete"), ("table_cell", "value", "replace"),
    ("diagram_edge", "target", "replace"), ("requirement", "$span", "contradict"),
]


def registry():
    return [dict(base.REGISTRY[f"MUT-{i:03d}"], transform="typed-span", nodeKind=k, field=f, operation=o)
            for i, (k, f, o) in enumerate(SPECS, 1)]


def replacement(op, value, span):
    if op == "delete":
        return None, ""
    if op == "invert" and type(value) is bool:
        alt = span.get("alternatives", {}).get(str(not value).lower())
        if alt is None:
            raise ValueError("explicit boolean rendering required")
        return not value, alt
    if op in ("increment", "decrement") and type(value) is int:
        new = value + (1 if op == "increment" else -1)
        if span["text"] != str(value) or new < 0:
            raise ValueError("numeric span or boundary invalid")
        return new, str(new)
    if op in ("and_or", "or_and", "compare"):
        mapping = {"and_or": {"and": "or"}, "or_and": {"or": "and"},
                   "compare": {"lt": "le", "le": "lt", "gt": "ge", "ge": "gt"}}[op]
        if value not in mapping:
            raise ValueError("operator precondition failed")
        new = mapping[value]
    elif op == "reverse" and isinstance(value, list) and len(value) > 1:
        new = list(reversed(value))
    elif op in ("replace", "add", "expand", "shrink", "contradict"):
        new = span.get("replacementValue")
        if new is None or new == value:
            raise ValueError("explicit distinct replacement required")
    else:
        raise ValueError("operator precondition failed")
    rendering = span.get("replacementText") if op not in ("and_or", "or_and", "compare") else \
        span.get("alternatives", {}).get(new)
    if not isinstance(rendering, str) or rendering == span["text"]:
        raise ValueError("distinct source rendering required")
    return new, rendering


def mutate(artifact, operator_id, seed):
    if not re.fullmatch(r"MUT-\d{3}", operator_id) or not 1 <= int(operator_id[4:]) <= len(SPECS):
        raise ValueError("unknown operator")
    if type(seed) is not int:
        raise ValueError("integer seed required")
    source = artifact["text"]
    kind, field, op = SPECS[int(operator_id[4:])-1]
    candidates = []
    for node in artifact.get("nodes", []):
        if node.get("kind") != kind or not node.get("id"):
            continue
        span = (node.get("spans") or {}).get(field)
        if not span or field != "$span" and field not in node.get("fields", {}):
            continue
        a, b = span.get("start"), span.get("end")
        if type(a) is not int or type(b) is not int or not 0 <= a <= b <= len(source) or source[a:b] != span.get("text"):
            continue
        value = node.get("fields", {}).get(field)
        try:
            new, text = replacement(op, value, span)
        except ValueError:
            continue
        if text != span["text"]:
            candidates.append((node, span, new, text))
    base_record = dict(operatorId=operator_id, operatorRevision=1, seed=seed,
        sourceDigest=base.sha(source), artifactDigest=digest(artifact), generatorVersion="typed-span-1")
    if not candidates:
        return dict(base_record, validity="NOT_APPLICABLE", reason="target or rendering unavailable")
    node, span, new, text = sorted(candidates, key=lambda c: digest([seed, operator_id, c[0]["id"]]))[0]
    start, end = span["start"], span["end"]
    changed = source[:start] + text + source[end:]
    validity, why = base.validity_of(source, changed)
    if validity == "VALID":
        validity = "UNRESOLVED"
    fields = copy.deepcopy(node.get("fields", {}))
    if field != "$span":
        fields[field] = new
    patch = dict(nodeId=node["id"], field=field, before=span["text"], after=text, start=start, end=end,
                 beforeValue=node.get("fields", {}).get(field), afterValue=new)
    return dict(base_record, mutationId="M-" + digest([base_record, patch])[:24], validity=validity,
                reason=why + "; independent semantic review required", patch=patch,
                mutatedText=changed, mutatedDigest=base.sha(changed), updatedFields=fields)


def chain(artifact, operators, seed):
    if not 2 <= len(operators) <= 4:
        raise ValueError("higher-order mutation requires 2 to 4 operators")
    current = copy.deepcopy(artifact)
    patches = []
    for i, op in enumerate(operators):
        rec = mutate(current, op, seed + i)
        if rec["validity"] != "UNRESOLVED" or not rec.get("patch"):
            return dict(validity="NOT_APPLICABLE", reason="component unavailable or equivalent",
                        sourceDigest=base.sha(artifact["text"]), operatorIds=operators, seed=seed)
        p = rec["patch"]
        patches.append(p)
        delta = len(p["after"]) - (p["end"] - p["start"])
        current["text"] = rec["mutatedText"]
        for node in current["nodes"]:
            if node["id"] == p["nodeId"]:
                node["fields"] = rec["updatedFields"]
            for field, span in list(node.get("spans", {}).items()):
                a, b = span["start"], span["end"]
                if a >= p["end"]:
                    span["start"], span["end"] = a + delta, b + delta
                elif b > p["start"]:
                    del node["spans"][field]
    original = base.sha(artifact["text"])
    final = base.sha(current["text"])
    if original == final:
        return dict(validity="EQUIVALENT", reason="combined text unchanged", sourceDigest=original,
                    operatorIds=operators, seed=seed)
    body = dict(sourceDigest=original, artifactDigest=digest(artifact), generatorVersion="typed-span-1",
                operatorIds=operators, seed=seed, patches=patches, mutatedDigest=final)
    return dict(body, mutationId="M-" + digest(body)[:24], validity="UNRESOLVED",
                reason="combined semantics require independent review", mutatedText=current["text"])
