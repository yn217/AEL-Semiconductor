"""Condition splitting for docs/90 §8.5. Results are candidates, never verified facts."""
import hashlib
import itertools
import json

MAX_CELLS = 100000
UNDEFINED = "undefined_candidate"
COMPARE_KINDS = ("eq", "ne", "lt", "le", "gt", "ge")


def bool_split():
    return [dict(value=False, kind="false"), dict(value=True, kind="true"),
            dict(value=None, kind="unknown")]


def integer_split(k, lower, upper):
    if not all(type(x) is int for x in (k, lower, upper)) or lower > upper:
        raise ValueError("Invalid integer domain")
    points = [v for v in (k - 1, k, k + 1) if lower <= v <= upper]
    ranges = []
    if lower <= k - 1:
        ranges.append(dict(kind="below", lower=lower, upper=min(k - 1, upper)))
    if lower <= k <= upper:
        ranges.append(dict(kind="at", lower=k, upper=k))
    if k + 1 <= upper:
        ranges.append(dict(kind="above", lower=max(k + 1, lower), upper=upper))
    return dict(points=points, ranges=ranges, kContained=lower <= k <= upper)


def enum_split(values):
    if (not isinstance(values, list) or not values or
            any(not isinstance(v, str) or not v for v in values) or len(set(values)) != len(values)):
        raise ValueError("Enum values must be a non-empty unique list")
    return [dict(value=v) for v in values]


def cross_check(axes, rules):
    """axes: {name: [atoms]}; rules: {id: {axis: set(atoms)}} (missing axis = any)."""
    names = sorted(axes)
    if any(not axes[n] for n in names) or any(set(r) - set(names) for r in rules.values()):
        return dict(status="unknown", exhaustive="unknown", exclusive="unknown", holes=[], overlaps=[])
    size = 1
    for n in names:
        size *= len(axes[n])
    if size > MAX_CELLS:
        return dict(status="limit", exhaustive="unknown", exclusive="unknown", holes=[], overlaps=[])
    holes, overlaps = [], []
    for combo in itertools.product(*(axes[n] for n in names)):
        cell = dict(zip(names, combo))
        hit = [rid for rid, r in sorted(rules.items())
               if all(a not in r or cell[a] in r[a] for a in names)]
        if not hit:
            holes.append(cell)
        elif len(hit) > 1:
            overlaps.append(dict(cell=cell, rules=hit))
    return dict(status="checked", exhaustive=not holes, exclusive=not overlaps,
                holes=holes, overlaps=overlaps)


UNKNOWN = "unknown"


def _is_unknown(value):
    return value is None or value == UNKNOWN or (isinstance(value, dict) and value.get("status") == "unknown")


def apply_updates(pre, updates, resolution=None, *, phase=None, domain=None):
    """All updates read the same pre. Differing writes to one target stay undefined
    unless resolution[target] names a winning update id. A writer whose value is unknown
    (None, "unknown" or {status: unknown}) makes the target unknown unless the named
    winner is itself known; unknown is never reported as a conflict or a value."""
    resolution = resolution or {}
    by_target, seen = {}, set()
    for u in updates:
        key = (u["target"], u["id"])
        if key in seen:
            raise ValueError("Duplicate update id for target: " + u["target"])
        seen.add(key)
        by_target.setdefault(u["target"], []).append(u)
    post, conflicts, unknowns = dict(pre), [], []
    for target, items in sorted(by_target.items()):
        values = {u["id"]: u["expr"](dict(pre)) for u in items}
        winner = resolution.get(target)
        if winner in values:
            chosen = values[winner]
            if _is_unknown(chosen):
                post[target] = UNKNOWN
                unknowns.append(dict(target=target, writers=sorted(values)))
            else:
                post[target] = chosen
            continue
        known = {repr(v) for v in values.values() if not _is_unknown(v)}
        if len(known) > 1:
            post[target] = UNDEFINED
            conflicts.append(dict(target=target, writers=sorted(values), status=UNDEFINED))
            continue
        if any(_is_unknown(v) for v in values.values()):
            post[target] = UNKNOWN
            unknowns.append(dict(target=target, writers=sorted(values)))
            continue
        post[target] = next(iter(values.values()))
    return dict(post=post, conflicts=conflicts, unknowns=unknowns, phase=phase, domain=domain)


def split_condition(text, domains, *, language=None, expected_context=None, actual_context=None,
                    phase=None, domain=None):
    """Split a condition per docs/90 §8.5 and evaluate every cell on the sael-expr-v1 path.

    domains: {ref: {kind: bool} | {kind: int, k, lower, upper} | {kind: enum, values}}.
    Only Bool values and integer boundary points are evaluated; integer ranges and enum
    values are listed unevaluated (status unknown) because the spec gives no rule that a
    range or an enum is represented by one value. A ref without a domain, a language other
    than sael-expr-v1, or a snapshot/profile mismatch yields no cells and no value."""
    import expression_engine as engine
    import expression_model as model

    def stop(status, code, message, **extra):
        return dict(status=status, cells=[], diagnostics=[dict(code=code, message=message)], **extra)

    if language is not None and language != engine.GRAMMAR:
        return stop("unsupported", "LANGUAGE_VERSION", f"language {language!r} is not {engine.GRAMMAR}")
    if expected_context is not None or actual_context is not None:
        if expected_context is None or actual_context is None:
            return stop("unknown", "CONTEXT_MISSING", "both expected and actual context are required")
        problems = model.context_mismatch_problems(expected_context, actual_context)
        if problems:
            return stop("error", "CONTEXT_MISMATCH", "; ".join(problems))
    analysis = engine.analyze(text)
    if analysis["status"] in ("unsupported", "error", "limit"):
        return dict(status=analysis["status"], cells=[], diagnostics=analysis["diagnostics"])
    refs = analysis["dependencies"]
    missing = [r for r in refs if r not in domains]
    if missing:
        return stop("unknown", "NO_DOMAIN", "no domain declared for: " + ", ".join(missing))
    tree = engine._parse(text)

    def int_constant(node):
        if node["kind"] == "literal":
            text = node["text"]
            if (text[1:] if text.startswith("-") else text).isdigit():
                return int(text)
        if node["kind"] == "neg" and node["operand"]["kind"] == "literal" and node["operand"]["text"].isdigit():
            return -int(node["operand"]["text"])
        return None

    def boundaries(ref):
        found = set()
        for item, _ in engine._walk(tree):
            if item["kind"] in COMPARE_KINDS:
                for a, b in ((item["left"], item["right"]), (item["right"], item["left"])):
                    if a["kind"] == "ref" and a["text"] == ref:
                        found.add(int_constant(b))
        return found

    atoms, ranges = {}, {}
    try:
        for ref in refs:
            d = domains[ref]
            kind = d.get("kind")
            if kind == "bool":
                atoms[ref] = [dict(label=str(c["kind"]), binding=None if c["value"] is None
                                   else dict(type="Bool", value=c["value"])) for c in bool_split()]
            elif kind == "int":
                s = integer_split(d["k"], d["lower"], d["upper"])
                if boundaries(ref) != {d["k"]}:
                    return stop("unknown", "BOUNDARY_MISMATCH",
                                f"comparisons with {ref} do not use exactly the declared k={d['k']}")
                atoms[ref] = [dict(label=str(v), binding=dict(type="Int", value=v)) for v in s["points"]]
                ranges[ref] = s["ranges"]
            elif kind == "enum":
                atoms[ref] = [dict(label=str(c["value"]), binding=None) for c in enum_split(d["values"])]
            else:
                return stop("unknown", "BAD_DOMAIN", f"domain of {ref} has no recognised kind")
    except (KeyError, ValueError) as error:
        return stop("error", "BAD_DOMAIN", str(error))
    size = 1
    for ref in refs:
        size *= max(len(atoms[ref]), 1)
    if size > MAX_CELLS:
        return stop("limit", "CELL_LIMIT", "split exceeds the cell limit")
    cells = []
    for combo in itertools.product(*(atoms[r] for r in refs)):
        bindings = {r: a["binding"] for r, a in zip(refs, combo) if a["binding"] is not None}
        enum_only = any(domains[r]["kind"] == "enum" for r in refs)
        if enum_only:
            result = dict(status="unknown", diagnostics=[dict(code="ENUM_NOT_EVALUATED", message="enum values are not bound by sael-expr-v1")])
        else:
            result = engine.analyze(text, bindings)
        cell = dict(selections={r: a["label"] for r, a in zip(refs, combo)}, status=result["status"],
                    diagnostics=result.get("diagnostics", []))
        if result["status"] == "value":
            cell["value"] = result["value"]
        cells.append(cell)
    snapshot_id = expected_context.get("snapshotId") if expected_context else None
    profile_id = expected_context.get("profileId") if expected_context else None
    digest = input_digest(text, domains, language=engine.GRAMMAR, phase=phase, domain=domain,
                          snapshot_id=snapshot_id, profile_id=profile_id)
    return dict(status="split", cells=cells, refs=refs, ranges=ranges, rangesEvaluated=False,
                diagnostics=[], partitionId=digest, inputDigest=digest, phase=phase, domain=domain,
                snapshotId=snapshot_id, profileId=profile_id,
                provenance=dict(grammar=engine.GRAMMAR, text=text))


def input_digest(text, domains, *, language, phase, domain, snapshot_id, profile_id):
    payload = dict(text=text, domains=domains, language=language, phase=phase, domain=domain,
                   snapshotId=snapshot_id, profileId=profile_id)
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def is_stale(result, current_digest):
    return result.get("inputDigest") != current_digest


def sample_at(series, domain, point, want_domain):
    """No cross-domain interpolation: other domain or missing sample -> unknown."""
    if domain is None or want_domain is None or domain != want_domain or point not in series:
        return dict(status="unknown", value=None)
    return dict(status="known", value=series[point])
