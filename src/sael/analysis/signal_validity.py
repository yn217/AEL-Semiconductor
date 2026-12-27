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


@dataclass(frozen=True)
class Obligation:
    id: str
    kind: str
    guard: dict | None
    expectation: dict
    sourceAnchorRefs: tuple


@dataclass(frozen=True)
class Contract:
    id: str
    revision: int
    profileId: str
    observableRef: str
    domainRef: str
    phase: str
    bitRanges: tuple
    validPredicate: dict
    obligations: tuple
    sourceAnchorRefs: tuple


def parse_contract(obj, width):
    _exact(obj, CONTRACT_FIELDS, "SignalValidityContract")
    ranges = obj["bitRanges"]
    if not isinstance(ranges, list) or not ranges:
        raise ContractError("bitRanges must be a non-empty list")
    parsed = []
    for r in ranges:
        if (not isinstance(r, list) or len(r) != 2 or any(type(x) is not int for x in r)
                or not 0 <= r[1] <= r[0] < width):
            raise ContractError(f"bitRange {r} outside elaborated width {width}")
        parsed.append((r[0], r[1]))
    # Validate intervals without allocating one object per elaborated bit.
    ordered = sorted(parsed, key=lambda r: r[1])
    if any(right[1] <= left[0] for left, right in zip(ordered, ordered[1:])):
        raise ContractError("bitRanges overlap")
    bit_count = sum(m - l + 1 for m, l in parsed)
    if type(obj["revision"]) is not int or obj["revision"] < 1:
        raise ContractError("revision must be a positive integer")
    if not isinstance(obj["obligations"], list):
        raise ContractError("obligations must be a list")
    obls = []
    for o in obj["obligations"]:
        _exact(o, OBLIGATION_FIELDS, "obligation")
        if o["kind"] not in KINDS:
            raise ContractError(f"obligation.kind must be one of {KINDS}")
        exp = o["expectation"]
        if not isinstance(exp, dict) or exp.get("kind") not in EXPECTATIONS:
            raise ContractError(f"expectation.kind must be one of {EXPECTATIONS}")
        if exp["kind"] == "literal" and (not isinstance(exp.get("value"), str) or set(exp["value"]) - set("01")
                                         or len(exp["value"]) != bit_count):
            raise ContractError("literal value must be a 0/1 string matching compared bit count")
        obls.append(Obligation(_text(o["id"], "obligation.id"), o["kind"],
                               _predicate(o["guard"], "guard", True), dict(exp),
                               _refs(o["sourceAnchorRefs"], "obligation.sourceAnchorRefs")))
    if not obls or len({o.id for o in obls}) != len(obls):
        raise ContractError("obligations must be non-empty with unique ids")
    return Contract(_text(obj["id"], "id"), obj["revision"], _text(obj["profileId"], "profileId"),
                    _text(obj["observableRef"], "observableRef"), _text(obj["domainRef"], "domainRef"),
                    _text(obj["phase"], "phase"), tuple(parsed), _predicate(obj["validPredicate"], "validPredicate"),
                    tuple(obls), _refs(obj["sourceAnchorRefs"], "sourceAnchorRefs"))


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


def _bits(value, ranges):
    """Pick compared bits (MSB-first) from a full-width MSB-first 01xz string."""
    if (not isinstance(value, str) or not value or set(value.lower()) - set("01xz")
            or any(m >= len(value) or l < 0 or m < l for m, l in ranges)):
        return None
    value = value.lower()
    w = len(value)
    return "".join(value[w - 1 - b] for m, l in ranges for b in range(m, l - 1, -1))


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


def evaluate(contract, obligation, sample, scope_digest, prior=None):
    """sample: {eventRef, signals:{name: 01xz string|None}}; prior: earlier-edge signals for hold."""
    signals = {k: (v.lower() if isinstance(v, str) else v) for k, v in sample["signals"].items()}
    validity = {"true": "valid", "false": "invalid", "unknown": "unknown"}[
        _eval_predicate(contract.validPredicate, signals)]
    raw = signals.get(contract.observableRef)
    comp = _bits(raw, contract.bitRanges) if raw is not None else None
    observation = classify(comp)
    exp_kind = obligation.expectation["kind"]

    def out(status, reason):
        return {"contractRef": f"{contract.id}@{contract.revision}", "obligationRef": obligation.id,
                "scopeDigest": scope_digest, "eventRef": sample["eventRef"], "validity": validity,
                "expectationKind": exp_kind, "observation": observation,
                "comparedBitRanges": [list(r) for r in contract.bitRanges], "status": status, "reason": reason,
                "sourceRefs": list(obligation.sourceAnchorRefs)}

    guard_states = [_eval_predicate(obligation.guard, signals)] if obligation.guard else []
    if obligation.kind == "value":
        # validity gates value obligations only; hold/reset obligations need their own guard
        guard_states.append({"valid": "true", "invalid": "false", "unknown": "unknown"}[validity])
    if "false" in guard_states:
        return out("not_applicable", "guard false")
    if "unknown" in guard_states:
        return out("unknown", "guard unknown")
    if exp_kind == "dont_care":
        return out("not_applicable", "explicit dont_care")
    if observation == "missing":
        return out("unknown", "observation missing")
    if exp_kind == "literal":
        if observation != "known":
            return out("fail", f"known value required but {observation}")
        ok = comp == obligation.expectation["value"]
        return out("pass" if ok else "fail", "literal match" if ok else "literal mismatch")
    if exp_kind == "hold":
        before = None if prior is None else prior.get(contract.observableRef)
        if before is None:
            return out("unknown", "prior observation missing")
        pre = _bits(before, contract.bitRanges)
        if pre is None:
            return out("unknown", "prior observation incomplete")
        if classify(pre) != "known" or observation != "known":
            if obligation.expectation.get("compare") == "case_equality":
                return out("pass" if pre == comp else "fail", "case equality")
            return out("unknown", "X/Z hold comparison method not specified")
        return out("pass" if pre == comp else "fail", "held" if pre == comp else "changed")
    return out("unknown", f"expectation {exp_kind} not decidable")
