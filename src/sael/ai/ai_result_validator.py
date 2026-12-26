"""SEC-035 §4/§13: capability gate and expected-set validation of external AI results. Pure logic."""
from __future__ import annotations

import json

_STATES = ("SUPPORTED", "UNSUPPORTED", "UNKNOWN")


def capability_state(profile, name):
    caps = profile.get("capabilities") if isinstance(profile, dict) else None
    state = caps.get(name) if isinstance(caps, dict) else None
    return state if state in _STATES else "UNKNOWN"


def check_auto_execution(profile, required=("nonInteractive", "structuredOutput")):
    """Only SUPPORTED capabilities justify automatic execution; otherwise fall back to manual exchange."""
    blocked = {n: capability_state(profile, n) for n in required if capability_state(profile, n) != "SUPPORTED"}
    return {"mode": "automatic" if not blocked else "manual", "blocked": blocked}


def _reject_dups(pairs):
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate key")
    return dict(pairs)


def validate_results(raw, expected_ids, source_revision, input_digest, trailer=None):
    """raw: bytes of result.jsonl. Raw is never altered; invalid lines are reported, not repaired."""
    expected = set(expected_ids)
    valid, duplicates, invalid, outside = {}, [], [], []
    for n, raw_line in enumerate(raw.splitlines(), 1):
        try:
            line = raw_line.decode("utf-8")
        except UnicodeDecodeError:
            invalid.append({"line": n, "reason": "invalid-utf8"})
            continue
        if not line.strip():
            continue
        try:
            rec = json.loads(line, object_pairs_hook=_reject_dups)
        except ValueError:
            invalid.append({"line": n, "reason": "malformed-json"})
            continue
        if not isinstance(rec, dict) or not isinstance(rec.get("obligationId"), str):
            invalid.append({"line": n, "reason": "missing-obligationId"})
            continue
        oid = rec["obligationId"]
        if rec.get("sourceRevision") != source_revision or rec.get("inputDigest") != input_digest:
            invalid.append({"line": n, "reason": "revision-or-digest-mismatch"})
        elif not rec.get("evidence"):
            invalid.append({"line": n, "reason": "missing-evidence"})
        elif oid not in expected:
            outside.append(oid)
        elif oid in valid:
            duplicates.append(oid)
        else:
            valid[oid] = rec
    remaining = sorted(expected - set(valid))
    complete = isinstance(trailer, dict) and trailer.get("complete") is True
    if not remaining and complete and not (invalid or duplicates or outside):
        state = "COMPLETE"
    elif valid or remaining or invalid or duplicates or outside:
        state = "PARTIAL"
    else:
        state = "EMPTY"
    return {"state": state, "expectedCount": len(expected), "validCount": len(valid),
            "remainingCount": len(remaining), "remaining": remaining, "duplicates": duplicates,
            "invalid": invalid, "outsideExpected": outside, "trailerPresent": trailer is not None}
