"""Signal validity vs data observation, evaluated as separate axes (docs/signal-validity-contract.md, EXT-112 candidate).

Synthetic scalar judgement only: no RTL parsing and no 4-state simulator is involved.
"""
from dataclasses import dataclass
from pathlib import Path
import re

VALIDITY = ("valid", "invalid", "unknown")
OBSERVATION = ("known", "contains_x", "contains_z", "mixed_xz", "missing")
STATUS = ("pass", "fail", "not_applicable", "unknown", "not_run", "stale")
KINDS = ("value", "hold", "knownness", "forbidden_value", "consumption", "stability")
EXPECTATIONS = ("literal", "expression", "hold", "dont_care", "undefined", "unknown")
ROLES = ("output", "stimulus")
CONTRACT_FIELDS = ("id", "revision", "profileId", "observableRef", "domainRef", "phase", "bitRanges",
                   "validPredicate", "obligations", "sourceAnchorRefs")
OBLIGATION_FIELDS = ("id", "kind", "guard", "expectation", "sourceAnchorRefs")


class ContractError(ValueError):
    pass


def _text(v, name):
    if not isinstance(v, str) or not v:
        raise ContractError(f"{name} must be a non-empty string")
    return v


def _exact(obj, fields, name):
    if not isinstance(obj, dict):
        raise ContractError(f"{name} must be an object")
    missing = [f for f in fields if f not in obj]
    extra = [f for f in obj if f not in fields]
    if missing or extra:
        raise ContractError(f"{name} fields mismatch: missing={missing} extra={extra}")


def _refs(v, name):
    if not isinstance(v, list) or not v or not all(isinstance(r, str) and r for r in v):
        raise ContractError(f"{name} must be a non-empty list of anchor refs")
    return tuple(v)


def _predicate(p, name, allow_none=False):
    if p is None and allow_none:
        return None
    if not isinstance(p, dict) or set(p) != {"signal", "equals"}:
        raise ContractError(f"{name} must be {{signal, equals}}")
    _text(p["signal"], f"{name}.signal")
    if not isinstance(p["equals"], str) or not p["equals"] or set(p["equals"]) - set("01"):
        raise ContractError(f"{name}.equals must be a 0/1 string")
    return dict(p)


def _ranges(v, width, name):
    if not isinstance(v, list):
        raise ContractError(f"{name} must be a list")
    parsed = []
    for r in v:
        if (not isinstance(r, list) or len(r) != 2 or any(type(x) is not int for x in r)
                or not 0 <= r[1] <= r[0] < width):
            raise ContractError(f"{name} {r} outside elaborated width {width}")
        parsed.append((r[0], r[1]))
    # Validate intervals without allocating one object per elaborated bit.
    ordered = sorted(parsed, key=lambda r: r[1])
    if any(right[1] <= left[0] for left, right in zip(ordered, ordered[1:])):
        raise ContractError(f"{name} overlap")
    return tuple(parsed)


def _count(ranges):
    return sum(m - l + 1 for m, l in ranges)


def _intersect(a, b):
    out = []
    for m1, l1 in a:
        for m2, l2 in b:
            lo, hi = max(l1, l2), min(m1, m2)
            if lo <= hi:
                out.append((hi, lo))
    return tuple(sorted(out, key=lambda r: -r[0]))


@dataclass(frozen=True)
class Obligation:
    id: str
    kind: str
    guard: dict | None
    expectation: dict
    sourceAnchorRefs: tuple
    ranges: tuple


@dataclass(frozen=True)
class Contract:
    id: str
    revision: int
    profileId: str
    observableRef: str
    domainRef: str
    phase: str
    width: int
    bitRanges: tuple
    validPredicate: dict
    obligations: tuple
    sourceAnchorRefs: tuple


def _obligation(o, ranges, width):
    _exact(o, OBLIGATION_FIELDS, "obligation")
    if o["kind"] not in KINDS:
        raise ContractError(f"obligation.kind must be one of {KINDS}")
    exp = o["expectation"]
    if not isinstance(exp, dict) or exp.get("kind") not in EXPECTATIONS:
        raise ContractError(f"expectation.kind must be one of {EXPECTATIONS}")
    if "bitRanges" in exp:
        own = _ranges(exp["bitRanges"], width, "expectation.bitRange")
        effective = _intersect(ranges, own)
        if _count(effective) != _count(own):
            raise ContractError("expectation bitRanges outside contract bitRanges")
    else:
        effective = ranges
    count = _count(effective)
    if exp["kind"] == "literal" and "value" in exp:
        if not isinstance(exp["value"], str) or set(exp["value"]) - set("01") or len(exp["value"]) != count:
            raise ContractError("literal value must be a 0/1 string matching compared bit count")
    if o["kind"] == "forbidden_value":
        if exp["kind"] != "literal" or "value" not in exp or exp.get("role") not in ROLES:
            raise ContractError("forbidden_value needs a literal value and role output|stimulus")
        if exp["role"] == "stimulus":
            _text(exp.get("signal"), "expectation.signal")
    return Obligation(_text(o["id"], "obligation.id"), o["kind"], _predicate(o["guard"], "guard", True),
                      dict(exp), _refs(o["sourceAnchorRefs"], "obligation.sourceAnchorRefs"), effective)


def parse_contract(obj, width):
    _exact(obj, CONTRACT_FIELDS, "SignalValidityContract")
    if not obj["bitRanges"]:
        raise ContractError("bitRanges must be a non-empty list")
    ranges = _ranges(obj["bitRanges"], width, "bitRange")
    if type(obj["revision"]) is not int or obj["revision"] < 1:
        raise ContractError("revision must be a positive integer")
    if not isinstance(obj["obligations"], list):
        raise ContractError("obligations must be a list")
    obls = tuple(_obligation(o, ranges, width) for o in obj["obligations"])
    if not obls or len({o.id for o in obls}) != len(obls):
        raise ContractError("obligations must be non-empty with unique ids")
    return Contract(id=_text(obj["id"], "id"), revision=obj["revision"],
                    profileId=_text(obj["profileId"], "profileId"),
                    observableRef=_text(obj["observableRef"], "observableRef"),
                    domainRef=_text(obj["domainRef"], "domainRef"), phase=_text(obj["phase"], "phase"),
                    width=width, bitRanges=ranges, validPredicate=_predicate(obj["validPredicate"], "validPredicate"),
                    obligations=obls, sourceAnchorRefs=_refs(obj["sourceAnchorRefs"], "sourceAnchorRefs"))


_ANCHOR = re.compile(r"^(?P<path>[^#]+)#L(?P<a>\d+)(?:-(?P<b>\d+))?$")


def locate_valid_predicate(contract, root):
    """Bind validPredicate to RTL lines inside the contract's own source anchors (no inference outside them).

    Returns {signal, status: located|unresolved, lines: [{ref, path, line, text}], diagnostics: [...]}.
    A signal that does not appear in any anchored range stays unresolved; no line is guessed.
    """
    signal = contract.validPredicate["signal"]
    word = re.compile(rf"(?<![A-Za-z0-9_$]){re.escape(signal)}(?![A-Za-z0-9_$])")
    lines, diags = [], []
    root = Path(root).resolve()
    for ref in contract.sourceAnchorRefs:
        m = _ANCHOR.match(ref)
        if not m:
            diags.append({"ref": ref, "reason": "anchor must be path#Lstart[-end]"})
            continue
        a, b = int(m["a"]), int(m["b"] or m["a"])
        path = (root / m["path"]).resolve()
        if root not in path.parents or not path.is_file():
            diags.append({"ref": ref, "reason": "source file not found under root"})
            continue
        text = path.read_text(encoding="utf-8").splitlines()
        if a < 1 or b < a or b > len(text):
            diags.append({"ref": ref, "reason": "line range outside file"})
            continue
        for n in range(a, b + 1):
            if word.search(text[n - 1].split("//", 1)[0]):
                lines.append({"ref": ref, "path": m["path"], "line": n, "text": text[n - 1].strip()})
    return {"signal": signal, "status": "located" if lines else "unresolved", "lines": lines, "diagnostics": diags}


def observed_widths(samples):
    """Per-signal width from sample values; None when the width is inconsistent across samples."""
    widths = {}
    for s in samples:
        if not isinstance(s, dict) or not isinstance(s.get("signals"), dict):
            continue
        for name, v in s["signals"].items():
            if isinstance(v, str):
                widths[name] = None if widths.get(name, len(v)) != len(v) else len(v)
    return widths


def check_static(contract, *, signal_widths, scope=None, capabilities=None):
    """Static checks run before evaluation. obligationId is None for contract-level diagnostics."""
    diags = []

    def add(stage, reason, obligation=None):
        diags.append({"stage": stage, "reason": reason, "obligationId": obligation})

    def need(name, width, obligation=None):
        seen = signal_widths.get(name)
        if seen is None:
            add("reference", f"{name} is not observed or has inconsistent width", obligation)
        elif width is not None and seen != width:
            add("width", f"{name} width {seen} differs from {width}", obligation)

    need(contract.observableRef, contract.width)
    need(contract.validPredicate["signal"], len(contract.validPredicate["equals"]))
    for o in contract.obligations:
        if o.guard:
            need(o.guard["signal"], len(o.guard["equals"]), o.id)
        if o.expectation.get("role") == "stimulus":
            need(o.expectation["signal"], contract.width, o.id)
        if capabilities is not None and o.kind not in capabilities:
            add("capability", f"{o.kind} is not supported by the profile", o.id)
    scope = scope or {}
    if "profileId" in scope and scope["profileId"] != contract.profileId:
        add("type", "profile differs from contract")
    if "domainRef" in scope and scope["domainRef"] != contract.domainRef:
        add("type", "domain differs from contract")
    if "phase" in scope and scope["phase"] != contract.phase:
        add("phase", "phase differs from contract")
    return diags


def _word(value, width):
    if not isinstance(value, str) or len(value) != width or set(value.lower()) - set("01xz"):
        return None
    return value.lower()


def _bits(word, ranges):
    """Compared bits (MSB-first) from a full-width MSB-first word; ranges are already within width."""
    w = len(word)
    return "".join(word[w - 1 - b] for m, l in ranges for b in range(m, l - 1, -1))


def classify(bits):
    if bits is None:
        return "missing"
    x, z = "x" in bits, "z" in bits
    return "mixed_xz" if x and z else "contains_x" if x else "contains_z" if z else "known"


def _eval_predicate(pred, signals):
    """Return 'true'/'false'/'unknown'; X/Z or missing never collapses to false."""
    v = signals.get(pred["signal"])
    if not isinstance(v, str) or len(v) != len(pred["equals"]) or set(v) - set("01"):
        return "unknown"
    return "true" if v == pred["equals"] else "false"


def aggregate(rows):
    statuses = [r["status"] for r in rows]
    if not statuses:
        return "not_run"
    if "fail" in statuses:
        return "fail"
    if any(s in ("unknown", "not_run", "stale") for s in statuses):
        return "incomplete"
    if all(s == "not_applicable" for s in statuses):
        return "not_applicable"
    return "pass"


def mark_stale(row, contract):
    """Evidence recorded against another contract revision is stale, never pass."""
    if row["contractRef"] == f"{contract.id}@{contract.revision}":
        return row
    return {**row, "status": "stale", "reason": f"evidence from {row['contractRef']} is older than the contract"}


def evaluate(contract, obligation, sample, scope_digest, prior=None, static_reason=None):
    """sample: {eventRef, signals:{name: 01xz string|None}}; prior: earlier-edge signals for hold."""
    signals = {k: (v.lower() if isinstance(v, str) else v) for k, v in sample["signals"].items()}
    validity = {"true": "valid", "false": "invalid", "unknown": "unknown"}[
        _eval_predicate(contract.validPredicate, signals)]
    raw = signals.get(contract.observableRef)
    word = _word(raw, contract.width)
    comp = _bits(word, obligation.ranges) if word is not None else None
    observation = classify(comp)
    exp = obligation.expectation
    exp_kind = exp["kind"]

    def out(status, reason):
        return {"contractRef": f"{contract.id}@{contract.revision}", "obligationRef": obligation.id,
                "obligationKind": obligation.kind, "scopeDigest": scope_digest, "eventRef": sample["eventRef"],
                "validity": validity, "expectationKind": exp_kind, "expected": exp.get("value"),
                "observed": comp, "observation": observation,
                "comparedBitRanges": [list(r) for r in obligation.ranges], "status": status, "reason": reason,
                "sourceRefs": list(obligation.sourceAnchorRefs)}

    if static_reason:
        return out("unknown", static_reason)
    if not obligation.ranges:
        return out("not_applicable", "all bits excluded")
    if obligation.kind == "consumption" and obligation.guard is None:
        return out("unknown", "consumption guard not specified")
    guard_states = [_eval_predicate(obligation.guard, signals)] if obligation.guard else []
    if obligation.kind in ("value", "stability"):
        guard_states.append({"valid": "true", "invalid": "false", "unknown": "unknown"}[validity])
    if "false" in guard_states:
        return out("not_applicable", "guard false")
    if "unknown" in guard_states:
        return out("unknown", "guard unknown")
    if exp_kind == "dont_care":
        return out("not_applicable", "explicit dont_care")
    if obligation.kind == "forbidden_value":
        if exp["role"] == "stimulus":
            stim_word = _word(signals.get(exp["signal"]), contract.width)
            subject = _bits(stim_word, obligation.ranges) if stim_word is not None else None
            label = "stimulus"
        else:
            subject, label = comp, "output"
        if subject is None:
            return out("unknown", f"forbidden {label} missing or incomplete")
        if set(subject) - set("01"):
            return out("unknown", f"forbidden {label} has X/Z; match undecided")
        hit = subject == exp["value"]
        return out("fail" if hit else "pass",
                   f"forbidden {label} observed" if hit else f"forbidden {label} absent")
    if observation == "missing":
        width_error = isinstance(raw, str) and len(raw) != contract.width
        return out("unknown", "sample width mismatch" if width_error else "observation missing")
    if obligation.kind == "value" and exp_kind == "literal" and "value" not in exp:
        return out("unknown", "expected value missing")
    if obligation.kind == "knownness" or (exp_kind == "literal" and "value" not in exp):
        ok = observation == "known"
        return out("pass" if ok else "fail", "known value" if ok else f"known value required but {observation}")
    if exp_kind == "literal":
        if observation != "known":
            return out("fail", f"known value required but {observation}")
        ok = comp == exp["value"]
        return out("pass" if ok else "fail", "literal match" if ok else "literal mismatch")
    if exp_kind == "hold":
        before = None if prior is None else prior.get(contract.observableRef)
        if before is None:
            return out("unknown", "prior observation missing")
        pre_word = _word(before, contract.width)
        if pre_word is None:
            return out("unknown", "prior observation incomplete")
        pre = _bits(pre_word, obligation.ranges)
        if classify(pre) != "known" or observation != "known":
            if exp.get("compare") == "case_equality":
                return out("pass" if pre == comp else "fail", "case equality")
            return out("unknown", "X/Z hold comparison method not specified")
        return out("pass" if pre == comp else "fail", "held" if pre == comp else "changed")
    return out("unknown", f"expectation {exp_kind} not decidable")
