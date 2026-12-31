"""SEC-013 candidate: strict JSONL framing, per-record structural checks (L0-L6), partial acceptance.

Structural acceptance is not semantic correctness (L7 review stays pending)."""
import json
import hashlib
import math
from dataclasses import dataclass

CONTRACT_VERSION = "candidate-1"
SUPPORTED_CONTRACT_VERSIONS = (CONTRACT_VERSION,)
DISPOSITIONS = ("EXTRACTED", "NO_REQUIREMENT", "NOT_APPLICABLE", "UNCERTAIN", "CONFLICT", "PARTIAL")
ORIGINS = ("EXPLICIT", "IMPLICIT", "DERIVED")
AST_OPS = {"symbol": None, "literal": None, "eq": 2, "ne": 2, "lt": 2, "le": 2, "gt": 2,
           "ge": 2, "and": (2, None), "or": (2, None), "not": 1, "implies": 2}
IDENT_FIELDS = ("contractVersion", "taskId", "attemptId", "scopeDigest", "inputDigest", "passId")
OBLIGATION_REQUIRED = IDENT_FIELDS + ("type", "obligationId", "occurrenceId", "perspectiveId",
                                      "perspectiveRevision", "disposition", "requirements",
                                      "findings", "unprocessedRanges")
OBLIGATION_OPTIONAL = ("reason", "scopeChecked", "applicability", "questions", "unresolvedRefs",
                       "conflicts", "metadata", "extension")
REQUIREMENT_REQUIRED = ("localDraftId", "origin", "statement", "evidence", "unresolvedFields")
REQUIREMENT_OPTIONAL = ("condition", "effect", "unformalized", "relatedObligations", "timing")


@dataclass(frozen=True)
class Policy:
    max_record_bytes: int = 256 * 1024
    max_total_bytes: int = 64 * 1024 * 1024
    max_depth: int = 32
    max_array: int = 1000
    max_string: int = 20000


class Reject(Exception):
    def __init__(self, layer, code, pointer="", detail=""):
        super().__init__(f"{layer} {code} {pointer} {detail}")
        self.layer, self.code, self.pointer, self.detail = layer, code, pointer, detail


def _dup_hook(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise Reject("L1", "DUPLICATE_KEY", "/" + k)
        out[k] = v
    return out


def _bad_constant(name):
    raise Reject("L1", "NON_FINITE_NUMBER", detail=name)


def _finite_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise Reject("L1", "NON_FINITE_NUMBER")
    return number


def _scalar_string(value):
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise Reject("L1", "INVALID_UNICODE_SCALAR")


def _depth(value, limit, level=1):
    if level > limit:
        raise Reject("L1", "NESTING_TOO_DEEP")
    if isinstance(value, dict):
        for k, v in value.items():
            _scalar_string(k)
            _depth(v, limit, level + 1)
    elif isinstance(value, list):
        for v in value:
            _depth(v, limit, level + 1)
    elif isinstance(value, str):
        _scalar_string(value)


def parse_strict(raw, policy=Policy()):
    if isinstance(raw, str):
        raw = raw.encode("utf-8", "surrogatepass")
    if len(raw) > policy.max_record_bytes:
        raise Reject("L0", "RECORD_TOO_LARGE")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise Reject("L0", "INVALID_UTF8")
    if text.startswith("﻿"):
        raise Reject("L0", "BOM")
    try:
        value = json.loads(text, object_pairs_hook=_dup_hook, parse_constant=_bad_constant, parse_float=_finite_float)
    except Reject:
        raise
    except RecursionError:
        raise Reject("L1", "NESTING_TOO_DEEP")
    except ValueError as exc:
        raise Reject("L1", "INVALID_JSON", detail=str(exc))
    _depth(value, policy.max_depth)
    if not isinstance(value, dict):
        raise Reject("L1", "NOT_OBJECT")
    return value


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _str(v, ptr, policy, nonempty=True):
    if not isinstance(v, str) or (nonempty and not v.strip()):
        raise Reject("L2", "TYPE_MISMATCH", ptr, "non-empty string required")
    if len(v) > policy.max_string:
        raise Reject("L2", "STRING_TOO_LONG", ptr)


def _list(v, ptr, policy):
    if not isinstance(v, list):
        raise Reject("L2", "TYPE_MISMATCH", ptr, "array required")
    if len(v) > policy.max_array:
        raise Reject("L2", "ARRAY_TOO_LARGE", ptr)


def _keys(obj, required, optional, ptr):
    for k in required:
        if k not in obj:
            raise Reject("L2", "MISSING_FIELD", f"{ptr}/{k}")
    for k in obj:
        if k not in required and k not in optional:
            raise Reject("L2", "UNKNOWN_FIELD", f"{ptr}/{k}")


def field_state(obj, key):
    """UNSPECIFIED (key absent), NULL, EMPTY ('' / [] / {}) or VALUE."""
    if key not in obj:
        return "UNSPECIFIED"
    v = obj[key]
    if v is None:
        return "NULL"
    if isinstance(v, (str, list, dict)) and len(v) == 0:
        return "EMPTY"
    return "VALUE"


BOOL_OPS = ("eq", "ne", "lt", "le", "gt", "ge", "and", "or", "not", "implies")
LOGIC_OPS = ("and", "or", "not", "implies")
ORDER_OPS = ("lt", "le", "gt", "ge")


def _ast_type(node, symbols):
    """'bool', 'value' or None (unknown) for an already shape-checked node."""
    op = node["op"]
    if op in BOOL_OPS:
        return "bool"
    if op == "literal":
        return "bool" if isinstance(node["value"], bool) else "value"
    t = (symbols or {}).get(node["name"])
    return {"bool": "bool", "int": "value", "uint": "value", "bitvector": "value"}.get(t)


def _check_ast_types(node, ptr, symbols):
    op = node["op"]
    if op == "symbol":
        if symbols is not None and node["name"] not in symbols:
            raise Reject("L6", "AST_UNKNOWN_SYMBOL", ptr + "/name", node["name"])
        return
    if op == "literal":
        return
    types = [_ast_type(a, symbols) for a in node["args"]]
    for i, t in enumerate(types):
        if op in LOGIC_OPS and t == "value":
            raise Reject("L6", "AST_TYPE_MISMATCH", f"{ptr}/args/{i}", f"{op} needs boolean operand")
        if op in BOOL_OPS and op not in LOGIC_OPS and node["args"][i]["op"] in BOOL_OPS:
            raise Reject("L6", "AST_TYPE_MISMATCH", f"{ptr}/args/{i}", f"{op} needs value operand")
        if op in ORDER_OPS and t == "bool":
            raise Reject("L6", "AST_TYPE_MISMATCH", f"{ptr}/args/{i}", f"{op} needs ordered operand")
    if op in ("eq", "ne") and None not in types and types[0] != types[1]:
        raise Reject("L6", "AST_TYPE_MISMATCH", ptr + "/args", "operand types differ")


def check_ast(node, ptr, policy, symbols=None):
    """L6: operator, arity, operand types and (when a symbol table is given) symbol references."""
    _check_ast_shape(node, ptr, policy)
    _check_ast_types(node, ptr, symbols)
    _walk_types(node, ptr, symbols)


def _walk_types(node, ptr, symbols):
    if "args" in node:
        for i, a in enumerate(node["args"]):
            _check_ast_types(a, f"{ptr}/args/{i}", symbols)
            _walk_types(a, f"{ptr}/args/{i}", symbols)


def _check_ast_shape(node, ptr, policy):
    if not isinstance(node, dict) or "op" not in node:
        raise Reject("L6", "AST_NOT_NODE", ptr)
    op = node["op"]
    if not isinstance(op, str) or op not in AST_OPS:
        raise Reject("L6", "AST_UNKNOWN_OP", ptr, str(op))
    if op == "symbol":
        if set(node) != {"op", "name"}:
            raise Reject("L6", "AST_BAD_SHAPE", ptr)
        _str(node["name"], ptr + "/name", policy)
        return
    if op == "literal":
        if set(node) != {"op", "value"}:
            raise Reject("L6", "AST_BAD_SHAPE", ptr)
        v = node["value"]
        sized = (isinstance(v, dict) and set(v) == {"value", "width", "signed"}
                 and type(v["value"]) is int and type(v["width"]) is int and v["width"] > 0
                 and type(v["signed"]) is bool)
        if not (isinstance(v, (bool, int, str)) or sized):
            raise Reject("L6", "AST_BAD_LITERAL", ptr + "/value")
        return
    if set(node) != {"op", "args"}:
        raise Reject("L6", "AST_BAD_SHAPE", ptr)
    args = node["args"]
    _list(args, ptr + "/args", policy)
    spec = AST_OPS[op]
    lo, hi = (spec, spec) if isinstance(spec, int) else spec
    if len(args) < lo or (hi is not None and len(args) > hi):
        raise Reject("L6", "AST_ARITY", ptr + "/args", f"{op} got {len(args)}")
    for i, a in enumerate(args):
        _check_ast_shape(a, f"{ptr}/args/{i}", policy)


def _check_requirement(req, ptr, policy, occurrences, occurrence_id, symbols=None):
    if not isinstance(req, dict):
        raise Reject("L2", "TYPE_MISMATCH", ptr)
    _keys(req, REQUIREMENT_REQUIRED, REQUIREMENT_OPTIONAL, ptr)
    _str(req["localDraftId"], ptr + "/localDraftId", policy)
    if req["origin"] not in ORIGINS:
        raise Reject("L2", "UNKNOWN_ENUM", ptr + "/origin", str(req["origin"]))
    _str(req["statement"], ptr + "/statement", policy)
    _list(req["unresolvedFields"], ptr + "/unresolvedFields", policy)
    ev = req["evidence"]
    _list(ev, ptr + "/evidence", policy)
    if not ev:
        raise Reject("L5", "EVIDENCE_MISSING", ptr + "/evidence")
    for i, e in enumerate(ev):
        p = f"{ptr}/evidence/{i}"
        if not isinstance(e, dict):
            raise Reject("L2", "TYPE_MISMATCH", p)
        _keys(e, ("occurrenceId", "locatorRef", "quote"), (), p)
        for k in ("occurrenceId", "locatorRef", "quote"):
            _str(e[k], f"{p}/{k}", policy)
        occ = occurrences.get(e["occurrenceId"])
        if occ is None or e["occurrenceId"] != occurrence_id:
            raise Reject("L5", "EVIDENCE_OCCURRENCE_MISMATCH", p + "/occurrenceId")
        text = occ.get("locators", {}).get(e["locatorRef"])
        if text is None:
            raise Reject("L5", "LOCATOR_UNKNOWN", p + "/locatorRef")
        if e["quote"] not in text:
            raise Reject("L5", "QUOTE_NOT_IN_SOURCE", p + "/quote")
    for k in ("condition", "effect"):
        if k in req:
            check_ast(req[k], f"{ptr}/{k}", policy, symbols)
    if "unformalized" in req:
        u = req["unformalized"]
        if not isinstance(u, dict):
            raise Reject("L2", "TYPE_MISMATCH", ptr + "/unformalized")
        _keys(u, ("text", "reason"), (), ptr + "/unformalized")
        _str(u["text"], ptr + "/unformalized/text", policy)
        _str(u["reason"], ptr + "/unformalized/reason", policy)
        if "effect" in req or "condition" in req:
            raise Reject("L6", "UNFORMALIZED_WITH_AST", ptr + "/unformalized")
    elif "effect" not in req and "condition" not in req:
        raise Reject("L6", "NO_FORMAL_OR_UNFORMALIZED", ptr)


def _check_ranges(ranges, ptr, policy):
    _list(ranges, ptr, policy)
    for i, r in enumerate(ranges):
        p = f"{ptr}/{i}"
        if not isinstance(r, dict):
            raise Reject("L2", "TYPE_MISMATCH", p)
        _keys(r, ("occurrenceId", "locatorRef", "reason"), (), p)
        for k in r:
            _str(r[k], f"{p}/{k}", policy)


def check_obligation(rec, manifest, policy=Policy()):
    """Validate one obligation record against the manifest. Raises Reject."""
    _keys(rec, OBLIGATION_REQUIRED, OBLIGATION_OPTIONAL, "")
    if rec["type"] != "obligation":
        raise Reject("L2", "WRONG_TYPE", "/type")
    for k in IDENT_FIELDS + ("obligationId", "occurrenceId", "perspectiveId"):
        _str(rec[k], "/" + k, policy)
    if not _is_int(rec["perspectiveRevision"]) or rec["perspectiveRevision"] < 1:
        raise Reject("L2", "TYPE_MISMATCH", "/perspectiveRevision")
    if rec["disposition"] not in DISPOSITIONS:
        raise Reject("L2", "UNKNOWN_ENUM", "/disposition", str(rec["disposition"]))
    for k in IDENT_FIELDS:
        if rec[k] != manifest[k]:
            raise Reject("L3", "IDENTITY_MISMATCH", "/" + k)
    if rec["contractVersion"] not in SUPPORTED_CONTRACT_VERSIONS:
        raise Reject("L3", "UNKNOWN_CONTRACT_VERSION", "/contractVersion", rec["contractVersion"])
    exp = manifest["expected"].get(rec["obligationId"])
    if exp is None:
        raise Reject("L4", "UNKNOWN_OBLIGATION", "/obligationId")
    for k in ("occurrenceId", "perspectiveId"):
        if rec[k] != exp[k]:
            raise Reject("L4", "OUT_OF_SCOPE", "/" + k)
    if rec["perspectiveRevision"] != exp["perspectiveRevision"]:
        raise Reject("L5", "PERSPECTIVE_REVISION_MISMATCH", "/perspectiveRevision")
    reqs = rec["requirements"]
    _list(reqs, "/requirements", policy)
    _list(rec["findings"], "/findings", policy)
    for i, req in enumerate(reqs):
        _check_requirement(req, f"/requirements/{i}", policy, manifest["occurrences"], rec["occurrenceId"],
                           manifest.get("symbols"))
    ids = [r["localDraftId"] for r in reqs]
    if len(set(ids)) != len(ids):
        raise Reject("L6", "DUPLICATE_LOCAL_DRAFT_ID", "/requirements")
    _check_ranges(rec["unprocessedRanges"], "/unprocessedRanges", policy)
    for i, span in enumerate(rec["unprocessedRanges"]):
        occurrence = manifest["occurrences"].get(span["occurrenceId"])
        if span["occurrenceId"] != rec["occurrenceId"] or occurrence is None \
                or span["locatorRef"] not in occurrence.get("locators", {}):
            raise Reject("L5", "UNPROCESSED_RANGE_OUT_OF_SCOPE", f"/unprocessedRanges/{i}")
    d = rec["disposition"]
    if d == "EXTRACTED" and rec["unprocessedRanges"]:
        raise Reject("L5", "EXTRACTED_WITH_UNPROCESSED_RANGES", "/unprocessedRanges")

    def need(key, as_list=False):
        # unspecified, null and empty are reported as distinct states; none satisfies the contract
        state = field_state(rec, key)
        if state in ("UNSPECIFIED", "NULL"):
            raise Reject("L2", "DISPOSITION_FIELD_MISSING", "/" + key, f"{d}:{state}")
        if as_list:
            _list(rec[key], "/" + key, policy)
            if not rec[key]:
                raise Reject("L2", "DISPOSITION_FIELD_MISSING", "/" + key, f"{d}:EMPTY")
        else:
            _str(rec[key], "/" + key, policy)

    if d == "EXTRACTED":
        if not reqs:
            raise Reject("L2", "DISPOSITION_FIELD_MISSING", "/requirements", d)
        return rec
    if d == "PARTIAL":
        if not rec["unprocessedRanges"] or not reqs:
            raise Reject("L2", "DISPOSITION_FIELD_MISSING", "/unprocessedRanges", d)
        return rec
    if reqs:
        raise Reject("L2", "DISPOSITION_FORBIDS_REQUIREMENTS", "/requirements", d)
    if d == "NO_REQUIREMENT":
        need("reason")
        need("scopeChecked", True)
    elif d == "NOT_APPLICABLE":
        need("reason")
        need("applicability")
    elif d == "UNCERTAIN":
        need("reason")
        need("questions", True)
    elif d == "CONFLICT":
        need("conflicts", True)
        for i, c in enumerate(rec["conflicts"]):
            if not isinstance(c, dict) or not isinstance(c.get("evidence"), list) or len(c["evidence"]) < 2:
                raise Reject("L2", "CONFLICT_NEEDS_TWO_EVIDENCE", f"/conflicts/{i}")
            seen = set()
            for j, e in enumerate(c["evidence"]):
                p = f"/conflicts/{i}/evidence/{j}"
                if not isinstance(e, dict):
                    raise Reject("L2", "TYPE_MISMATCH", p)
                _keys(e, ("occurrenceId", "locatorRef", "quote"), (), p)
                for k in ("occurrenceId", "locatorRef", "quote"):
                    _str(e[k], p + "/" + k, policy)
                locators = manifest["occurrences"].get(e["occurrenceId"], {}).get("locators", {})
                source = locators.get(e["locatorRef"])
                if source is None or e["quote"] not in source:
                    raise Reject("L5", "CONFLICT_EVIDENCE_UNVERIFIED", p)
                seen.add((e["occurrenceId"], e["locatorRef"], e["quote"]))
            if len(seen) < 2:
                raise Reject("L5", "CONFLICT_NEEDS_DISTINCT_EVIDENCE", f"/conflicts/{i}")
    if d in ("NO_REQUIREMENT", "NOT_APPLICABLE") and manifest.get("requireScopeEvidence"):
        refs = rec.get("scopeChecked")
        locators = manifest["occurrences"][rec["occurrenceId"]]["locators"]
        if not isinstance(refs, list) or not refs or any(not isinstance(r, str) or r not in locators for r in refs):
            raise Reject("L5", "NEGATIVE_SCOPE_UNVERIFIED", "/scopeChecked")
    return rec


def canonical(rec):
    return json.dumps(rec, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _split_lines(raw):
    parts = raw.split(b"\n")
    tail = parts.pop()
    return [p[:-1] if p.endswith(b"\r") else p for p in parts], tail


def ingest(raw, manifest, policy=Policy()):
    """L0-L6 inspection of a JSONL artifact. Content faults are reported, never raised."""
    result = {"artifactDigest": "sha256-" + hashlib.sha256(raw).hexdigest(),
              "validatorVersion": "ai_structured_output/1", "contractVersion": CONTRACT_VERSION,
              "accepted": [], "quarantined": [], "missing": [], "diagnostics": [],
              "streamComplete": False, "headerValid": False, "semanticReview": "PENDING",
              "counts": {}}
    q = result["quarantined"]

    def quarantine(line_no, layer, code, pointer="", detail="", obligation=None):
        q.append({"line": line_no, "layer": layer, "code": code, "pointer": pointer,
                  "detail": detail, "obligationId": obligation})

    def finish():
        got = {a["obligationId"] for a in result["accepted"]}
        result["missing"] = sorted(o for o in manifest["expected"] if o not in got)
        result["counts"] = {"expected": len(manifest["expected"]), "accepted": len(got),
                            "quarantined": len(q), "missing": len(result["missing"])}
        return result

    if len(raw) > policy.max_total_bytes:
        quarantine(0, "L0", "ARTIFACT_TOO_LARGE")
        return finish()
    lines, tail = _split_lines(raw)
    if tail.strip():
        quarantine(len(lines) + 1, "L0", "TRUNCATED_FINAL_RECORD", detail="no terminating newline")
    if not lines:
        quarantine(0, "L0", "EMPTY_STREAM")
        return finish()
    try:
        header = parse_strict(lines[0], policy)
        _keys(header, ("type",) + IDENT_FIELDS, ("metadata",), "")
        if header["type"] != "header":
            raise Reject("L2", "HEADER_MISSING", "/type")
        for k in IDENT_FIELDS:
            _str(header[k], "/" + k, policy)
            if header[k] != manifest[k]:
                raise Reject("L3", "IDENTITY_MISMATCH", "/" + k)
        if header["contractVersion"] not in SUPPORTED_CONTRACT_VERSIONS:
            raise Reject("L3", "UNKNOWN_CONTRACT_VERSION", "/contractVersion", header["contractVersion"])
    except Reject as r:
        quarantine(1, r.layer, "HEADER_" + r.code, r.pointer, r.detail)
        for i in range(len(lines) - 1):
            quarantine(i + 2, "L3", "HEADER_INVALID_ALL_QUARANTINED")
        return finish()
    result["headerValid"] = True
    body = lines[1:]
    trailer = None
    if body:
        try:
            last = parse_strict(body[-1], policy)
            if last.get("type") == "trailer":
                trailer, body = last, body[:-1]
        except Reject:
            pass
    seen = {}
    for idx, line in enumerate(body):
        n = idx + 2
        try:
            rec = parse_strict(line, policy)
            if rec.get("type") == "trailer":
                raise Reject("L0", "TRAILER_NOT_LAST")
            check_obligation(rec, manifest, policy)
        except Reject as r:
            ob = None
            try:
                ob = json.loads(line).get("obligationId")
            except Exception:
                pass
            quarantine(n, r.layer, r.code, r.pointer, r.detail, ob if isinstance(ob, str) else None)
            continue
        except (TypeError, ValueError, KeyError, RecursionError) as exc:
            quarantine(n, "L2", "INVALID_RECORD_SHAPE", detail=type(exc).__name__)
            continue
        oid, canon = rec["obligationId"], canonical(rec)
        if oid in seen:
            prev = seen[oid]
            if prev["canon"] == canon:
                result["diagnostics"].append({"code": "IDEMPOTENT_RESEND", "line": n, "obligationId": oid})
                continue
            if not prev.get("conflict"):
                prev["conflict"] = True
                result["accepted"] = [a for a in result["accepted"] if a["obligationId"] != oid]
                quarantine(prev["line"], "L4", "DUPLICATE_CONFLICT", obligation=oid)
            quarantine(n, "L4", "DUPLICATE_CONFLICT", obligation=oid)
            continue
        seen[oid] = {"canon": canon, "line": n}
        result["accepted"].append({"obligationId": oid, "line": n, "record": rec,
                                   "structuralStatus": "STRUCTURALLY_ACCEPTED", "semanticReview": "PENDING"})
    # Draft identifiers are scoped to the attempt, including across obligations.
    draft_owner = {}
    conflicting = set()
    for accepted in result["accepted"]:
        oid = accepted["obligationId"]
        for req in accepted["record"]["requirements"]:
            draft_id = req["localDraftId"]
            previous = draft_owner.setdefault(draft_id, oid)
            if previous != oid:
                conflicting.update((previous, oid))
    if conflicting:
        retained = []
        for accepted in result["accepted"]:
            if accepted["obligationId"] in conflicting:
                quarantine(accepted["line"], "L4", "DUPLICATE_LOCAL_DRAFT_ID",
                           "/requirements", obligation=accepted["obligationId"])
            else:
                retained.append(accepted)
        result["accepted"] = retained
    finish()
    if trailer is None:
        result["diagnostics"].append({"code": "TRAILER_MISSING_STREAM_INCOMPLETE"})
    else:
        try:
            _keys(trailer, ("type", "returnedCount"), ("declaredUnprocessed", "complete", "metadata"), "/trailer")
            if not _is_int(trailer["returnedCount"]):
                raise Reject("L2", "TYPE_MISMATCH", "/trailer/returnedCount")
            if "complete" in trailer and not isinstance(trailer["complete"], bool):
                raise Reject("L2", "TYPE_MISMATCH", "/trailer/complete")
            if "declaredUnprocessed" in trailer:
                _list(trailer["declaredUnprocessed"], "/trailer/declaredUnprocessed", policy)
            result["streamComplete"] = not (
                trailer.get("complete") is False or trailer.get("declaredUnprocessed")
            )
            if not result["streamComplete"]:
                result["diagnostics"].append({"code": "TRAILER_DECLARED_INCOMPLETE"})
            if trailer["returnedCount"] != len(body):
                result["diagnostics"].append({"code": "TRAILER_COUNT_MISMATCH",
                                              "declared": trailer["returnedCount"], "actual": len(body)})
                result["streamComplete"] = False
            if result["missing"] and trailer.get("complete") is True:
                result["diagnostics"].append({"code": "FALSE_COMPLETION_MARKER", "missing": result["missing"]})
        except Reject as r:
            result["diagnostics"].append({"code": "TRAILER_" + r.code})
    if result["missing"] or q or tail.strip():
        result["streamComplete"] = False
    return result


def convert_json_array(text, manifest):
    """Adapter: a fully parsed JSON array becomes JSONL. Broken arrays are never repaired."""
    try:
        value = json.loads(text, object_pairs_hook=_dup_hook, parse_constant=_bad_constant, parse_float=_finite_float)
        _depth(value, Policy().max_depth)
    except (Reject, ValueError, RecursionError) as exc:
        return None, {"code": "ARRAY_UNPARSEABLE", "detail": str(exc)}
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        return None, {"code": "ARRAY_SHAPE"}
    out = [{"type": "header", **{k: manifest[k] for k in IDENT_FIELDS}}] + value
    data = ("\n".join(json.dumps(v, ensure_ascii=False) for v in out) + "\n").encode("utf-8")
    return data, {"code": "ARRAY_CONVERTED", "policy": "json-array-to-jsonl", "records": len(value)}


def strip_code_fence(text):
    """Explicit adapter policy: remove one surrounding Markdown fence; the log records it."""
    s = text.strip()
    if s.startswith("```") and s.endswith("```") and s.count("```") == 2:
        inner = s[3:-3]
        inner = inner.split("\n", 1)[1] if "\n" in inner else inner
        return inner.rstrip("\n") + "\n", {"code": "CODE_FENCE_STRIPPED"}
    return text, None
