"""SEC-007 atomic requirement candidates (CANDIDATE contract; no schema/API change).

Library only, no AI: structural checks, source coverage, and bounded logical equivalence of a decomposition.
null is "undefined", never 0 or a default. Nothing is approved here; reviewState stays a human decision.
"""
import itertools

CLASSIFICATIONS = ("EXPLICIT", "INFERRED", "UNDEFINED")
REVIEW_STATES = ("PENDING", "APPROVED", "REJECTED", "HELD", "STALE")
RELATION_KINDS = ("simultaneous", "atomic_update", "ordering", "exclusive", "cardinality", "dependency", "exception")
MAX_SYMBOLS = 16
_NULLABLE = ("effect.value", "timing.clock", "timing.minCycles", "timing.maxCycles")


def _get(d, path):
    for part in path.split("."):
        if not isinstance(d, dict) or part not in d:
            return None
        d = d[part]
    return d


def validate_draft(d):
    """Structural findings for one draft; empty means well-formed."""
    out = []
    def add(code, **kw):
        out.append(dict(code=code, id=d.get("draftId") if isinstance(d, dict) else None, **kw))
    if not isinstance(d, dict):
        return [dict(code="NOT_OBJECT", id=None)]
    for field in ("draftId", "groupId", "scope", "sourceEvidence", "classification", "unresolvedFields", "reviewState"):
        if field not in d:
            add("MISSING_FIELD", field=field)
    if d.get("classification") not in CLASSIFICATIONS:
        add("BAD_CLASSIFICATION", value=d.get("classification"))
    if d.get("reviewState") not in REVIEW_STATES:
        add("BAD_REVIEW_STATE", value=d.get("reviewState"))
    evidence = d.get("sourceEvidence")
    if not isinstance(evidence, list) or not evidence:
        add("NO_EVIDENCE")
    else:
        for i, ev in enumerate(evidence):
            if not isinstance(ev, dict) or not all(isinstance(ev.get(k), str) and ev[k] for k in ("occurrenceId", "locatorRef", "quote")):
                add("BAD_EVIDENCE", index=i)
    unresolved = d.get("unresolvedFields")
    if isinstance(unresolved, list):
        for path in _NULLABLE:
            if _get(d, path) is None and path not in unresolved and _get(d, path.split(".")[0]) is not None:
                add("NULL_NOT_DECLARED_UNRESOLVED", field=path)
        for path in unresolved:
            if _get(d, path) is not None:
                add("RESOLVED_FIELD_LISTED", field=path)
    if d.get("classification") == "EXPLICIT" and d.get("sourceEvidence") and d.get("reviewState") == "APPROVED" and unresolved:
        add("APPROVED_WITH_UNRESOLVED", fields=list(unresolved))
    return out


def canonical(ast):
    """Normalized key for duplicate detection; operand order of and/or is ignored, structure is not flattened."""
    if ast is None:
        return None
    if "symbol" in ast:
        return ("s", ast["symbol"])
    op = ast.get("op")
    if op == "not":
        return ("not", canonical(ast["arg"]))
    return (op, tuple(sorted((canonical(a) for a in ast["args"]), key=repr)))


def _symbols(ast, acc):
    if "symbol" in ast:
        acc.add(ast["symbol"])
    elif ast["op"] == "not":
        _symbols(ast["arg"], acc)
    else:
        for a in ast["args"]:
            _symbols(a, acc)
    return acc


def _eval(ast, env):
    if "symbol" in ast:
        return env[ast["symbol"]]
    if ast["op"] == "not":
        return not _eval(ast["arg"], env)
    vals = (_eval(a, env) for a in ast["args"])
    return all(vals) if ast["op"] == "and" else any(vals)


def _implies(cond, effect):
    return dict(op="or", args=[dict(op="not", arg=cond), effect]) if cond else effect


def obligation_formula(obligations):
    """Conjunction of (condition -> effect symbol); effects are opaque symbols named effect:<label>."""
    return dict(op="and", args=[_implies(o.get("condition"), dict(symbol="effect:" + o["effect"])) for o in obligations])


def check_equivalence(original, children, assumptions=None):
    """F vs G over all assignments. EQUIVALENT / NOT_EQUIVALENT (counterexample) / UNKNOWN / VACUOUS.

    VACUOUS means the environment assumptions are unsatisfiable, so equivalence proves nothing."""
    f, g = obligation_formula(original), obligation_formula(children)
    names = _symbols(f, set()) | _symbols(g, set())
    if assumptions:
        names |= _symbols(assumptions, set())
    if len(names) > MAX_SYMBOLS:
        return dict(result="UNKNOWN", reason="symbol budget exceeded", symbols=len(names))
    names = sorted(names)
    satisfiable = False
    for bits in itertools.product((False, True), repeat=len(names)):
        env = dict(zip(names, bits))
        if assumptions and not _eval(assumptions, env):
            continue
        satisfiable = True
        if _eval(f, env) != _eval(g, env):
            return dict(result="NOT_EQUIVALENT", counterexample=env, original=_eval(f, env), decomposed=_eval(g, env))
    if not satisfiable:
        return dict(result="VACUOUS", reason="environment assumptions are unsatisfiable")
    return dict(result="EQUIVALENT", scope="modelled boolean structure only")


def check_group(group, drafts):
    """Cross-record findings for a decomposition group.

    group: groupId, source {text, start} (original compound obligation), children [draftId],
    relations [{id, kind, members}], requiredRelations [kind], originalObligations, decomposedObligations, assumptions (optional)."""
    findings, gid = [], group.get("groupId")
    by_id = {}
    for d in drafts:
        findings += validate_draft(d)
        if d.get("draftId") in by_id:
            findings.append(dict(code="DUPLICATE_ID", id=d.get("draftId")))
        by_id.setdefault(d.get("draftId"), d)
        if d.get("groupId") != gid:
            findings.append(dict(code="GROUP_MISMATCH", id=d.get("draftId"), expected=gid, actual=d.get("groupId")))
    children = [by_id.get(c) for c in group.get("children", [])]
    for cid, child in zip(group.get("children", []), children):
        if child is None:
            findings.append(dict(code="DANGLING_CHILD", id=cid))
    children = [c for c in children if c]
    seen = {}
    for c in children:
        key = repr((c.get("trigger"), canonical(c.get("guard")), c.get("effect"), c.get("scope")))
        if key in seen:
            findings.append(dict(code="DUPLICATE_OBLIGATION", id=c["draftId"], of=seen[key]))
        seen.setdefault(key, c["draftId"])
    for r in group.get("relations", []):
        if r.get("kind") not in RELATION_KINDS:
            findings.append(dict(code="BAD_RELATION_KIND", id=r.get("id"), value=r.get("kind")))
        for m in r.get("members", []):
            if m not in by_id:
                findings.append(dict(code="RELATION_MEMBER_MISSING", id=r.get("id"), member=m))
        if len(r.get("members", [])) < 2:
            findings.append(dict(code="RELATION_TOO_SMALL", id=r.get("id")))
    have = {r.get("kind") for r in group.get("relations", [])}
    for kind in group.get("requiredRelations", []):
        if kind not in have:
            findings.append(dict(code="RELATION_LOST", kind=kind))
    source = group.get("source") or {}
    text = source.get("text")
    if isinstance(text, str) and text:
        start, ranges = source.get("start", 0), []
        for c in children:
            for ev in c.get("sourceEvidence") or []:
                q = ev.get("quote") if isinstance(ev, dict) else None
                at = text.find(q) if isinstance(q, str) and q else -1
                if at < 0:
                    findings.append(dict(code="QUOTE_NOT_IN_SOURCE", id=c["draftId"], quote=q))
                else:
                    ranges.append((at, at + len(q)))
        gaps, cursor = [], 0
        for s, e in sorted(ranges):
            if s > cursor and text[cursor:s].strip():
                gaps.append((cursor + start, s + start))
            cursor = max(cursor, e)
        if cursor < len(text) and text[cursor:].strip():
            gaps.append((cursor + start, len(text) + start))
        for g in gaps:
            findings.append(dict(code="UNMAPPED_SOURCE", id=gid, startChar=g[0], endChar=g[1]))
    if group.get("originalObligations") is not None and group.get("decomposedObligations") is not None:
        eq = check_equivalence(group["originalObligations"], group["decomposedObligations"], group.get("assumptions"))
        if eq["result"] != "EQUIVALENT":
            findings.append(dict(code="SEMANTIC_" + eq["result"], id=gid, detail=eq))
    return findings


def mark_stale(drafts, current_digests):
    """Return drafts with reviewState STALE when their input digest no longer matches; originals are not mutated."""
    out = []
    for d in drafts:
        cur = current_digests.get(d.get("groupId"))
        if cur is not None and d.get("inputDigest") != cur and d.get("reviewState") != "STALE":
            d = dict(d, reviewState="STALE", staleFromState=d.get("reviewState"))
        out.append(d)
    return out


def merge_redecomposition(old, new):
    """Keep every previously decided draft; new drafts with an existing ID are added as superseding candidates."""
    kept = [dict(d) for d in old]
    ids = {d["draftId"] for d in kept}
    for d in new:
        if d["draftId"] in ids:
            prior = next(k for k in kept if k["draftId"] == d["draftId"])
            if prior.get("reviewState") in ("APPROVED", "REJECTED", "HELD") and {k: v for k, v in prior.items() if k not in ("reviewState",)} != {k: v for k, v in d.items() if k not in ("reviewState",)}:
                kept.append(dict(d, draftId=d["draftId"] + "#rev%d" % (1 + sum(x["draftId"].startswith(d["draftId"] + "#rev") for x in kept)),
                                 reviewState="PENDING", supersedes=d["draftId"]))
        else:
            kept.append(dict(d, reviewState="PENDING"))
            ids.add(d["draftId"])
    return kept


def filter_findings(findings, category):
    """UI filter categories: under_decomposed, over_decomposed, no_evidence, meaning_change."""
    codes = dict(under_decomposed={"UNMAPPED_SOURCE", "RELATION_LOST"},
                 over_decomposed={"DUPLICATE_OBLIGATION", "RELATION_TOO_SMALL"},
                 no_evidence={"NO_EVIDENCE", "BAD_EVIDENCE", "QUOTE_NOT_IN_SOURCE"},
                 meaning_change={"SEMANTIC_NOT_EQUIVALENT", "SEMANTIC_UNKNOWN", "SEMANTIC_VACUOUS"})[category]
    return [f for f in findings if f["code"] in codes]
