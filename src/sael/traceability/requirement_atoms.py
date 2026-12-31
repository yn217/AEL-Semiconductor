"""SEC-007 atomic requirement candidates (CANDIDATE contract; no schema/API change).

Library only, no AI: structural checks, source coverage, and bounded logical equivalence of a decomposition.
null is "undefined", never 0 or a default. Nothing is approved here; reviewState stays a human decision.
"""
import itertools
import json
import math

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
    if d.get("guard") is not None and not valid_guard(d["guard"]):
        add("INVALID_GUARD_AST")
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
    for f in _extension_findings(d):
        add(f.pop("code"), **f)
    return out


EVIDENCE_ROLES = ("primary", "supporting")
EVIDENCE_KINDS = ("text", "table_cell", "table_header", "footnote")
QUANTIFIER_KINDS = ("forall", "exists", "atmost", "atleast", "exactly")
EDGE_KINDS = ("prerequisite", "exception", "ordering", "related")
OVERFLOW_RULES = ("saturate", "wrap", "error")
_ORDERED_EDGES = ("prerequisite", "ordering")


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _extension_findings(d):
    """Optional ATOM-007/009/010/011/012/018 fields. Absent fields are not errors; present ones must be coherent.
    Field names are CANDIDATE (the issue's contract is not final)."""
    out, unresolved = [], d.get("unresolvedFields") or []
    evidence = [e for e in (d.get("sourceEvidence") or []) if isinstance(e, dict)]
    # ATOM-012: roles, table header / footnote targets, applied version
    if any("role" in e for e in evidence):
        roles = [e.get("role") for e in evidence]
        if any(r not in EVIDENCE_ROLES for r in roles):
            out.append(dict(code="BAD_EVIDENCE_ROLE"))
        if roles.count("primary") != 1:
            out.append(dict(code="PRIMARY_EVIDENCE_COUNT", count=roles.count("primary")))
        for i, e in enumerate(evidence):
            if not e.get("sourceVersion"):
                out.append(dict(code="EVIDENCE_VERSION_MISSING", index=i))
    for i, e in enumerate(evidence):
        kind = e.get("kind")
        if kind is not None and kind not in EVIDENCE_KINDS:
            out.append(dict(code="BAD_EVIDENCE_KIND", index=i, value=kind))
        if kind == "table_cell" and not e.get("headerRef"):
            out.append(dict(code="TABLE_HEADER_MISSING", index=i))
        if kind in ("footnote", "table_header") and not e.get("refTarget"):
            out.append(dict(code="EVIDENCE_REF_TARGET_MISSING", index=i, kind=kind))
    # ATOM-007: timing origin/end/transaction
    t = d.get("timing")
    if isinstance(t, dict):
        lo, hi = t.get("minCycles"), t.get("maxCycles")
        opted_in = any(k in t for k in ("startEvent", "endEvent", "transactionId"))
        if opted_in and (lo is not None or hi is not None) and not t.get("startEvent"):
            out.append(dict(code="TIMING_ORIGIN_MISSING"))
        if opted_in and (lo is not None or hi is not None) and not t.get("transactionId") and "timing.transactionId" not in unresolved:
            out.append(dict(code="TRANSACTION_UNDECLARED"))
        for k, v in (("minCycles", lo), ("maxCycles", hi)):
            if v is not None and (not _is_int(v) or v < 0):
                out.append(dict(code="TIMING_VALUE_INVALID", field=k))
        if _is_int(lo) and _is_int(hi) and lo > hi:
            out.append(dict(code="TIMING_RANGE_INVERTED"))
    # ATOM-009/010: number and type
    ty, num = d.get("type"), d.get("numeric")
    if ty is not None:
        if not isinstance(ty, dict) or not isinstance(ty.get("signed"), bool) or not _is_int(ty.get("width")) or ty["width"] < 1:
            out.append(dict(code="TYPE_INVALID"))
        else:
            rule = ty.get("overflow")
            if rule is None:
                if "type.overflow" not in unresolved:
                    out.append(dict(code="OVERFLOW_NOT_DECLARED_UNRESOLVED"))
            elif rule not in OVERFLOW_RULES or not ty.get("overflowEvidence"):
                out.append(dict(code="OVERFLOW_RULE_NOT_IN_SOURCE", value=rule))
    if num is not None:
        if not isinstance(num, dict) or not num.get("unit"):
            out.append(dict(code="UNIT_MISSING"))
        else:
            for k, inc in (("min", "minInclusive"), ("max", "maxInclusive")):
                if num.get(k) is not None and not isinstance(num.get(inc), bool):
                    out.append(dict(code="BOUNDARY_INCLUSION_MISSING", field=k))
            lo, hi = num.get("min"), num.get("max")
            def valid_bound(v):
                return v is None or type(v) is int or (type(v) is float and math.isfinite(v))
            if not valid_bound(lo) or not valid_bound(hi):
                out.append(dict(code="NUMERIC_BOUND_INVALID"))
                lo, hi = None, None
            if lo is not None and hi is not None and lo > hi:
                out.append(dict(code="RANGE_INVERTED"))
            if isinstance(ty, dict) and isinstance(ty.get("signed"), bool) and _is_int(ty.get("width")) and ty["width"] >= 1:
                w = ty["width"]
                def fits(n):
                    if ty["signed"]:
                        return (n if n >= 0 else ~n).bit_length() < w
                    return n >= 0 and n.bit_length() <= w
                # Compare by bit length instead of allocating 2**width for an
                # untrusted width. Floor/ceil preserve fractional boundaries.
                bounds = [n for v in (lo, hi) if v is not None for n in (math.floor(v), math.ceil(v))]
                if any(not fits(n) for n in bounds):
                    detail = dict(width=w, signed=ty["signed"])
                    if w <= 4096:
                        detail.update(typeMin=-(1 << (w - 1)) if ty["signed"] else 0,
                                      typeMax=(1 << (w - 1 if ty["signed"] else w)) - 1)
                    out.append(dict(code="RANGE_OUTSIDE_TYPE", **detail))
    # ATOM-011: quantifier
    q = d.get("quantifier")
    if q is not None:
        size = (q or {}).get("set", {}).get("size") if isinstance(q, dict) and isinstance(q.get("set"), dict) else None
        if not isinstance(q, dict) or q.get("kind") not in QUANTIFIER_KINDS or not _is_int(size) or size < 1:
            out.append(dict(code="QUANTIFIER_INVALID"))
        elif q["kind"] in ("atmost", "atleast", "exactly"):
            c = q.get("count")
            if not _is_int(c) or c < 0 or c > size:
                out.append(dict(code="QUANTIFIER_COUNT_INVALID", count=c, size=size))
    # ATOM-018: verification links never formalize an unapproved candidate
    for i, link in enumerate(d.get("verificationLinks") or []):
        if not isinstance(link, dict) or not link.get("obligationId"):
            out.append(dict(code="BAD_VERIFICATION_LINK", index=i))
    if d.get("requirementId") and d.get("reviewState") != "APPROVED":
        out.append(dict(code="UNAPPROVED_FORMALIZED", requirementId=d["requirementId"]))
    return out


def check_relations(group, by_id):
    """ATOM-005/007/016 group level: exception scope/priority, shared transaction, typed directed edges."""
    out, children = [], group.get("children", [])
    for r in group.get("relations", []):
        if r.get("kind") != "exception" or "general" not in r:
            continue
        g, e = by_id.get(r.get("general")), by_id.get(r.get("exception"))
        if g is None or e is None:
            out.append(dict(code="EXCEPTION_MEMBER_MISSING", id=r.get("id")))
            continue
        if not r.get("appliesTo"):
            out.append(dict(code="EXCEPTION_SCOPE_MISSING", id=r.get("id")))
        elif (g.get("effect") or {}).get("target") != r["appliesTo"] or (e.get("effect") or {}).get("target") != r["appliesTo"]:
            out.append(dict(code="EXCEPTION_SCOPE_MISMATCH", id=r.get("id"), appliesTo=r["appliesTo"]))
        prio = r.get("priority")
        if prio is None:
            if "priority" not in (r.get("unresolved") or []):
                out.append(dict(code="PRIORITY_NOT_DECLARED_UNRESOLVED", id=r.get("id")))
        elif not r.get("priorityEvidence"):
            out.append(dict(code="PRIORITY_NOT_IN_SOURCE", id=r.get("id"), value=prio))
    for tr in group.get("transactions", []):
        tids = set()
        for m in tr.get("members", []):
            t = (by_id.get(m) or {}).get("timing") or {}
            tids.add((t.get("transactionId"), t.get("startEvent")))
        if len(tids) > 1 or None in {x[0] for x in tids}:
            out.append(dict(code="TRANSACTION_MISMATCH", id=tr.get("id"), seen=sorted(map(repr, tids))))
    edges, adj = group.get("edges", []), {}
    seen = set()
    for ed in edges:
        k, a, b = ed.get("kind"), ed.get("from"), ed.get("to")
        if k not in EDGE_KINDS:
            out.append(dict(code="BAD_EDGE_KIND", id=ed.get("id"), value=k))
        if a not in by_id or b not in by_id:
            out.append(dict(code="EDGE_ENDPOINT_MISSING", id=ed.get("id")))
        elif a == b:
            out.append(dict(code="EDGE_SELF_LOOP", id=ed.get("id")))
        if (k, a, b) in seen:
            out.append(dict(code="DUPLICATE_EDGE", id=ed.get("id")))
        seen.add((k, a, b))
        if k in _ORDERED_EDGES:
            adj.setdefault((k, a), []).append(b)
    for kind in _ORDERED_EDGES:
        state = {}
        cyclic = False
        end = object()
        for _, root in (key for key in adj if key[0] == kind):
            if root in state:
                continue
            state[root] = 1
            stack = [(root, iter(adj.get((kind, root), ())))]
            while stack and not cyclic:
                node, edges = stack[-1]
                target = next(edges, end)
                if target is end:
                    state[node] = 2
                    stack.pop()
                elif state.get(target) == 1:
                    cyclic = True
                elif target not in state:
                    state[target] = 1
                    stack.append((target, iter(adj.get((kind, target), ()))))
            if cyclic:
                break
        if cyclic:
            out.append(dict(code="EDGE_CYCLE", kind=kind))
    return out


def valid_guard(ast):
    """Bound untrusted candidate trees before recursive evaluation or normalization."""
    pending, count = [(ast, 0)], 0
    while pending:
        node, depth = pending.pop()
        count += 1
        if depth > 64 or count > 1024 or not isinstance(node, dict):
            return False
        if "symbol" in node:
            if not isinstance(node["symbol"], str) or not node["symbol"] or "op" in node:
                return False
        elif node.get("op") == "not":
            pending.append((node.get("arg"), depth + 1))
        elif node.get("op") in ("and", "or"):
            args = node.get("args")
            if not isinstance(args, list) or not args or count + len(pending) + len(args) > 1024:
                return False
            pending.extend((arg, depth + 1) for arg in args)
        else:
            return False
    return True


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
        if c.get("guard") is not None and not valid_guard(c["guard"]):
            continue
        # Timing, type and numeric boundaries distinguish independent obligations.
        key = json.dumps((c.get("trigger"), canonical(c.get("guard")), c.get("effect"), c.get("scope"),
                          c.get("timing"), c.get("type"), c.get("numeric"), c.get("quantifier")),
                         sort_keys=True, separators=(",", ":"))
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
    findings += check_relations(group, by_id)
    have = {r.get("kind") for r in group.get("relations", [])}
    for kind in group.get("requiredRelations", []):
        if kind not in have:
            findings.append(dict(code="RELATION_LOST", kind=kind))
    source = group.get("source") or {}
    sources = group.get("sources") or [source]
    by_occurrence = {s.get("occurrenceId"): s for s in sources}
    ranges = {id(s): [] for s in sources}
    for c in children:
        for ev in c.get("sourceEvidence") or []:
            if not isinstance(ev, dict):
                continue
            s = by_occurrence.get(ev.get("occurrenceId"))
            if s is None and len(sources) == 1 and not sources[0].get("occurrenceId"):
                s = sources[0]  # legacy single-source groups
            q, text = ev.get("quote"), (s or {}).get("text")
            if not isinstance(q, str) or not q or not isinstance(text, str):
                findings.append(dict(code="SOURCE_NOT_FOUND", id=c["draftId"], occurrenceId=ev.get("occurrenceId")))
                continue
            at = text.find(q)
            if "startChar" in ev:
                at = ev["startChar"] - s.get("start", 0) if _is_int(ev["startChar"]) else -1
                if at < 0 or text[at:at + len(q)] != q:
                    at = -1
            elif at >= 0 and text.find(q, at + 1) >= 0:
                findings.append(dict(code="AMBIGUOUS_QUOTE", id=c["draftId"], quote=q))
            if at < 0:
                findings.append(dict(code="QUOTE_NOT_IN_SOURCE", id=c["draftId"], quote=q))
            else:
                ranges[id(s)].append((at, at + len(q)))
    for s in sources:
        text, start = s.get("text"), s.get("start", 0)
        if not isinstance(text, str) or not s.get("coverageRequired", True):
            continue
        cursor = 0
        for begin, end in sorted(ranges[id(s)]):
            if begin > cursor and text[cursor:begin].strip():
                findings.append(dict(code="UNMAPPED_SOURCE", id=gid, occurrenceId=s.get("occurrenceId"),
                                     startChar=cursor + start, endChar=begin + start))
            cursor = max(cursor, end)
        if cursor < len(text) and text[cursor:].strip():
            findings.append(dict(code="UNMAPPED_SOURCE", id=gid, occurrenceId=s.get("occurrenceId"),
                                 startChar=cursor + start, endChar=len(text) + start))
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
