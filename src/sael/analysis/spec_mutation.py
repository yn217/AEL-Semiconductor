"""Specification mutation testing core (SEC-031, candidate spec).

Operator registry, deterministic text mutation, validity checks, scoring and
blind-package isolation. Pure functions: the source text is never modified.
Only operators with a real transformer generate mutants; the others are
registered with transform "unimplemented" and report NOT_APPLICABLE. Detectability
is never guessed: it stays UNCERTAIN until an adjudicator records it.
"""
import difflib
import hashlib
import json
import re

GENERATOR_VERSION = 1
VALIDITY = ("VALID", "EQUIVALENT", "INVALID", "DUPLICATE", "UNRESOLVED", "NOT_APPLICABLE")
DETECTABILITY = ("DETECTABLE", "NOT_OBSERVABLE", "UNCERTAIN")
MODES = ("BLIND_REVIEW", "DIFFERENTIAL_REVIEW", "CROSS_DOCUMENT_REVIEW",
         "RTL_CONSISTENCY_REVIEW", "VERIFICATION_REVIEW")
OUTCOMES = ("KILLED", "PARTIAL", "SURVIVED", "UNRESOLVED", "NOT_RUN", "FAILED")


class NotApplicable(Exception):
    pass


_NAMES = """Requirement Deletion|Condition Deletion|Condition Addition|Condition Negation|AND to OR|OR to AND|Parenthesis Change|Action Deletion|Action Replacement|Prohibition Reversal|Exception Deletion|Exception Expansion|Exception Reduction|Priority Reversal|Priority Deletion|Mutual Exclusion Deletion|Concurrent Behavior Deletion|Hold Behavior Deletion|State Deletion|Transition Deletion|Transition Target Change|Transition Guard Change|Boundary Shift|Comparison Replacement|Maximum Value Change|Minimum Value Change|Bit Width Change|Signedness Change|Unit Change|Wrap Deletion|Reset Condition Deletion|Reset Polarity Change|Reset Value Change|Reset Release Change|Clock Domain Change|Synchronization Deletion|Latency Change|Timing Origin Change|Ordering Reversal|Timeout Deletion|Handshake Change|Backpressure Deletion|Signal Replacement|Resource Replacement|Reference Deletion|Reference Redirection|Footnote Deletion|Table Cell Change|Diagram Connection Change|Contradictory Requirement""".split("|")

_TARGET = {}
for _i in (1, 8, 9, 11, 12, 13, 16, 17, 18, 50):
    _TARGET[_i] = "requirement"
for _i in (2, 3, 4, 5, 6, 7, 10, 14, 15, 22, 24):
    _TARGET[_i] = "condition"
for _i in (19, 20, 21):
    _TARGET[_i] = "fsm"
for _i in (23, 25, 26, 27, 28, 29, 30):
    _TARGET[_i] = "numeric"
for _i in (31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42):
    _TARGET[_i] = "timing_reset"
for _i in (43, 44, 45, 46, 47):
    _TARGET[_i] = "reference"
_TARGET[48] = "table"
_TARGET[49] = "diagram"


def _t_delete_condition(text, rng, p):
    cond = p.get("condition")
    ms = list(re.finditer(r"(?:&&\s*)?%s(?:\s*&&)?" % re.escape(cond), text)) if cond else []
    if not ms:
        raise NotApplicable("condition not found in && chain")
    m = ms[rng % len(ms)]
    seg = m.group(0)
    if "&&" not in seg:
        raise NotApplicable("condition is not part of a conjunction")
    repl = " " if seg.startswith("&&") and seg.rstrip().endswith("&&") else ""
    return text[:m.start()] + repl + text[m.end():]


def _t_negate(text, rng, p):
    cond = p.get("condition")
    if not cond:
        raise NotApplicable("condition parameter required")
    if cond.startswith("!"):
        pos = list(re.finditer(re.escape(cond), text))
        if not pos:
            raise NotApplicable("condition not found")
        m = pos[rng % len(pos)]
        return text[:m.start()] + cond[1:] + text[m.end():]
    pos = list(re.finditer(r"(?<![\w!])%s\b" % re.escape(cond), text))
    if not pos:
        raise NotApplicable("condition not found")
    m = pos[rng % len(pos)]
    return text[:m.start()] + "!" + m.group(0) + text[m.end():]


def _swap(old, new):
    def f(text, rng, p):
        ms = list(re.finditer(re.escape(old), text))
        if not ms:
            raise NotApplicable("no %s in text" % old)
        m = ms[rng % len(ms)]
        return text[:m.start()] + new + text[m.end():]
    return f


def _t_boundary(text, rng, p):
    ms = list(re.finditer(r"(<=?|>=?)\s*(\d+)", text))
    if not ms:
        raise NotApplicable("no numeric comparison")
    m = ms[rng % len(ms)]
    n = int(m.group(2)) + (1 if (rng // 7) % 2 == 0 else -1)
    if n < 0:
        n += 2
    return text[:m.start(2)] + str(n) + text[m.end(2):]


def _t_comparison(text, rng, p):
    ms = list(re.finditer(r"(<=|>=|<|>)(?=\s*\w)", text))
    if not ms:
        raise NotApplicable("no comparison operator")
    m = ms[rng % len(ms)]
    return text[:m.start()] + {"<": "<=", "<=": "<", ">": ">=", ">=": ">"}[m.group(1)] + text[m.end():]


def _t_max(text, rng, p):
    v = p.get("value")
    if v is None or not re.search(r"\b%d\b" % v, text):
        raise NotApplicable("maximum value %r not present" % (v,))
    return re.sub(r"\b%d\b" % v, str(v + 1), text, count=1)


_TRANSFORMS = {2: _t_delete_condition, 31: _t_delete_condition, 4: _t_negate,
               5: _swap("&&", "||"), 6: _swap("||", "&&"), 23: _t_boundary,
               24: _t_comparison, 25: _t_max}


def _operator(n):
    return {"operatorId": "MUT-%03d" % n, "revision": 1, "name": _NAMES[n - 1],
            "targetType": _TARGET.get(n, "requirement"),
            "preconditions": ["target span exists in source text"],
            "expectedDiff": "single semantic change at the target span",
            "naReasons": ["target not found"],
            "oracle": "adjudicator-supplied (never inferred from general knowledge)",
            "evaluationModes": list(MODES),
            "transform": "text" if n in _TRANSFORMS else "unimplemented"}


REGISTRY = {"MUT-%03d" % n: _operator(n) for n in range(1, 51)}


def sha(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def _seed_index(seed, operator_id, text):
    return int(hashlib.sha256(("%s|%s|%s" % (seed, operator_id, sha(text))).encode()).hexdigest()[:8], 16)


def _normal(text):
    def sort_chain(m):
        return " && ".join(sorted(x.strip() for x in m.group(0).split("&&")))
    return re.sub(r"\s+", " ", re.sub(r"[^()|]+(?:&&[^()|]+)+", sort_chain, text)).strip()


def _balanced(text):
    depth = 0
    for ch in text:
        depth += (ch == "(") - (ch == ")")
        if depth < 0:
            return False
    return depth == 0


def validity_of(original, mutated):
    if mutated == original or _normal(mutated) == _normal(original):
        return "EQUIVALENT", "text or commutative normal form unchanged"
    if not _balanced(mutated) or re.search(r"(&&|\|\|)\s*(&&|\|\||\)|$)", mutated):
        return "INVALID", "syntax broken; route to parser evaluation"
    if re.search(r"MUT-\d|mutat", mutated, re.I) and not re.search(r"MUT-\d|mutat", original, re.I):
        return "INVALID", "mutation label leaked into artifact"
    return "VALID", "syntactic checks passed; semantic equivalence not proven"


def generate(text, operator_id, seed, family_id, base_ref, params=None, mode="BLIND_REVIEW"):
    """Return a mutation record (SEC-031 section 13). Never touches `text`."""
    op = REGISTRY.get(operator_id)
    if op is None:
        raise KeyError("unknown operator %s" % operator_id)
    if mode not in MODES:
        raise ValueError("unknown mode %s" % mode)
    params = params or {}
    key = json.dumps([operator_id, op["revision"], seed, sha(text), params, mode,
                      family_id, base_ref, GENERATOR_VERSION], sort_keys=True, ensure_ascii=False)
    rec = {"mutationId": "M-" + sha(key)[:12],
           "operatorId": operator_id, "operatorRevision": op["revision"], "familyId": family_id,
           "baseCaseRef": base_ref, "evaluationMode": mode, "seed": seed,
           "generatorVersion": GENERATOR_VERSION, "sourceDigest": sha(text), "params": params,
           "detectability": "UNCERTAIN", "reviewState": "DRAFT", "expectedFindingRefs": []}
    fn = _TRANSFORMS.get(int(operator_id[4:]))
    if fn is None:
        return dict(rec, validity="UNRESOLVED", reason="text transformer unavailable; use typed-span artifact",
                    mutatedText=None)
    try:
        mutated = fn(text, _seed_index(seed, operator_id, text), params)
    except NotApplicable as e:
        return dict(rec, validity="NOT_APPLICABLE", reason=str(e), mutatedText=None)
    validity, reason = validity_of(text, mutated)
    patch = "".join(difflib.unified_diff(text.splitlines(True), mutated.splitlines(True), "before", "after"))
    return dict(rec, validity=validity, reason=reason, mutatedText=mutated,
                mutatedDigest=sha(mutated), patch=patch)


def mark_duplicates(records):
    """Later records with the same mutated digest, scope and mode become DUPLICATE."""
    seen = set()
    out = []
    for r in records:
        r = dict(r)
        if r["validity"] == "VALID":
            key = (r["familyId"], r["baseCaseRef"], r["mutatedDigest"], r["evaluationMode"])
            if key in seen:
                r["validity"], r["reason"] = "DUPLICATE", "same mutated artifact, scope and mode"
            seen.add(key)
        out.append(r)
    return out


def adjudicate_detectability(rec, value, basis):
    if value not in DETECTABILITY:
        raise ValueError("bad detectability %r" % value)
    if not basis:
        raise ValueError("adjudication basis required")
    return dict(rec, detectability=value, detectabilityBasis=basis)


def score(records, outcomes):
    """Denominator is VALID and DETECTABLE records; PARTIAL earns no credit."""
    records = list(records)
    ids = [r["mutationId"] for r in records]
    if len(ids) != len(set(ids)) or set(outcomes) - set(ids):
        raise ValueError("duplicate mutation IDs or outcomes outside the run")
    counts = {k: 0 for k in OUTCOMES}
    excluded = {"EQUIVALENT": 0, "INVALID": 0, "DUPLICATE": 0, "UNRESOLVED_VALIDITY": 0,
                "NOT_APPLICABLE": 0, "NOT_OBSERVABLE": 0, "UNCERTAIN_DETECTABILITY": 0}
    for r in records:
        v = r["validity"]
        if v == "UNRESOLVED":
            excluded["UNRESOLVED_VALIDITY"] += 1
        elif v != "VALID":
            excluded[v] += 1
        elif r["detectability"] == "NOT_OBSERVABLE":
            excluded["NOT_OBSERVABLE"] += 1
        elif r["detectability"] != "DETECTABLE":
            excluded["UNCERTAIN_DETECTABILITY"] += 1
        else:
            o = outcomes.get(r["mutationId"], "NOT_RUN")
            if o not in OUTCOMES:
                raise ValueError("bad outcome %r" % o)
            counts[o] += 1
    den = sum(counts.values())
    judged = counts["KILLED"] + counts["PARTIAL"] + counts["SURVIVED"]
    return {"denominator": den, "counts": counts, "excluded": excluded,
            "strictScore": counts["KILLED"] / den if den else None,
            "judgedScore": counts["KILLED"] / judged if judged else None}


_FORBIDDEN = re.compile(r"MUT-\d{3}|mutation|mutant|golden|operator", re.I)


def blind_package(rec):
    """Evaluation input only: no operator, location, answer or base version."""
    if rec["validity"] != "VALID" or rec.get("mutatedText") is None:
        raise ValueError("only VALID mutants can be packaged")
    if rec["evaluationMode"] != "BLIND_REVIEW":
        raise ValueError("blind_package serves BLIND_REVIEW only")
    if _FORBIDDEN.search(rec["mutatedText"]):
        raise ValueError("answer leakage in artifact text")
    return {"packageId": "P-" + sha(rec["mutatedText"])[:12], "text": rec["mutatedText"]}


def mixed_blind_set(records, clean_texts, seed):
    """Shuffle clean controls into blind packages; the answer key is returned apart."""
    items = [(blind_package(r), r["mutationId"]) for r in records]
    for text in clean_texts:
        if _FORBIDDEN.search(text):
            raise ValueError("answer leakage in clean control")
        items.append(({"packageId": "P-" + sha(text)[:12], "text": text}, None))
    if len({p["packageId"] for p, _ in items}) != len(items):
        raise ValueError("identical blind artifacts require separate evaluation scopes")
    items.sort(key=lambda x: sha("%s|%s" % (seed, x[0]["packageId"])))
    return [i[0] for i in items], {i[0]["packageId"]: i[1] for i in items}


def check_family_isolation(records, split_by_family):
    return ["no split for family %s" % f
            for f in sorted({r["familyId"] for r in records} - set(split_by_family))]


def check_no_answer_in_package(pkg):
    errs = ["forbidden field " + k for k in sorted(set(pkg) - {"packageId", "text"})]
    if _FORBIDDEN.search(pkg.get("text", "")):
        errs.append("answer leakage in text")
    return errs
