"""Local fixed-trace checker assessment (EXT-129 candidate, unapproved).

Compares a checker's reports on a trace against an independent oracle that is
computed from stimulus only. Trace edits test the checker's input evaluation,
not RTL fault detection. A finite control run is never an equivalence proof and
never approves a checker.
"""
from collections import Counter
import hashlib
import inspect
import json

DEPTH = 8
REQUIRED = ("wr_en", "rd_en", "wr_accept", "rd_accept", "occupancy")
ROW_KEYS = {"cycle", "rst_n", *REQUIRED}
CONTRACT_KEYS = ("snapshotId", "obligationRef", "checkpointRef", "checkerRef", "oracleRef", "clock", "reset", "bounds")


def _digest(fn):
    try:
        src = inspect.getsource(fn)
    except OSError:
        src = fn.__code__.co_code.hex()
    return hashlib.sha256(src.encode()).hexdigest()


def fifo_oracle(rows, depth=DEPTH, initial=0):
    """Expected accepts/occupancy from inputs only; actual observations are ignored."""
    occ, out = initial, []
    for row in rows:
        if row.get("rst_n", 1) == 0:
            occ = 0
            out.append(dict(cycle=row["cycle"], wr_accept=0, rd_accept=0, occupancy=0))
            continue
        wr = bool(row["wr_en"]) and occ < depth
        rd = bool(row["rd_en"]) and occ > 0
        occ += wr - rd
        out.append(dict(cycle=row["cycle"], wr_accept=int(wr), rd_accept=int(rd), occupancy=occ))
    return out


ORACLE_DIGEST = _digest(fifo_oracle)


def _complete(rows):
    if not rows:
        return False
    for r in rows:
        if not isinstance(r, dict) or not set(r) <= ROW_KEYS:
            return False
        if type(r.get('cycle')) is not int or r['cycle'] < 0 or type(r.get('occupancy')) is not int:
            return False
        if any(type(r.get(k)) not in (bool, int) or r[k] not in (0, 1) for k in REQUIRED[:-1]):
            return False
        if 'rst_n' in r and (type(r['rst_n']) not in (bool, int) or r['rst_n'] not in (0, 1)):
            return False
    return all(a['cycle'] + 1 == b['cycle'] for a, b in zip(rows, rows[1:]))


def _oracle_verdict(rows, initial, approved):
    if not approved or not _complete(rows):
        return "unknown", None
    for exp, row in zip(fifo_oracle(rows, initial=initial), rows):
        for key in ("wr_accept", "rd_accept", "occupancy"):
            if exp[key] != row[key]:
                return "violating", dict(cycle=row["cycle"], signal=key)
    return "conformant", None


def checker_occupancy_only(rows, initial=0):
    prev, out = initial, []
    for row in rows:
        expected = 0 if row.get("rst_n", 1) == 0 else prev + row["wr_accept"] - row["rd_accept"]
        if row["occupancy"] != expected or not 0 <= row["occupancy"] <= DEPTH:
            out.append(dict(cycle=row["cycle"], checkpoint="CP-OCC"))
        prev = row["occupancy"]
    return out


def checker_full(rows, initial=0):
    out = checker_occupancy_only(rows, initial)
    for exp, row in zip(fifo_oracle(rows, initial=initial), rows):
        if exp["wr_accept"] != row["wr_accept"] or exp["rd_accept"] != row["rd_accept"]:
            out.append(dict(cycle=row["cycle"], checkpoint="CP-ACCEPT"))
    return out


def checker_off_by_one_cycle(rows, initial=0):
    return [dict(r, cycle=r["cycle"] + 1) for r in checker_full(rows, initial)]


def checker_suppressed(rows, initial=0):
    return []


def assess(case, checker, ran=True):
    """Return an AssessmentResult-shaped dict for one control case.

    case: caseRef, kind (normal|negative), rows, initial, CONTRACT_KEYS, oracleApproved,
    optional applicable (False = outside the specified applicability), terminated,
    recordedCheckerDigest, and for negative controls expected {cycle, checkpoint}.
    """
    rows, initial = case["rows"], case.get("initial", 0)
    digest = _digest(checker)
    contract = {k: case.get(k) for k in CONTRACT_KEYS}
    base = dict(caseRef=case["caseRef"], kind=case["kind"], contract=contract,
                assessmentRef="AR-" + hashlib.sha256(json.dumps(
                    [case["caseRef"], digest, ORACLE_DIGEST, rows, initial, contract],
                    sort_keys=True, default=str).encode()).hexdigest()[:16],
                checkerDigest=digest, oracleDigest=ORACLE_DIGEST,
                expectedDetectionRefs=[], observedDetectionRefs=[], firstMismatchRef=None,
                traceRef=case.get("traceRef"),
                limitations=["finite fixed-trace control; not equivalence, not RTL mutation, "
                             "not independent approval"])
    if not ran:
        return dict(base, oracleVerdict="unknown", checkerVerdict="unobserved", status="not_run")
    if case.get("recordedCheckerDigest") not in (None, digest):
        return dict(base, oracleVerdict="unknown", checkerVerdict="unobserved", status="stale")
    contract_ok = all(v is not None for v in contract.values())
    if case.get("applicable") is False:
        oracle, mismatch = "not_applicable", None
    else:
        oracle, mismatch = _oracle_verdict(rows, initial, approved=case.get("oracleApproved") is True and contract_ok)
    complete = oracle != "unknown" and case.get("terminated", True)
    expected = case.get("expected")
    if expected:
        base["expectedDetectionRefs"] = [f"{expected['checkpoint']}@{expected['cycle']}"]
    try:
        reports = checker(rows, initial) if _complete(rows) else None
        if reports is not None:
            if not isinstance(reports, list) or any(not isinstance(r, dict) or type(r.get('cycle')) is not int
                    or not isinstance(r.get('checkpoint'), str) or not r['checkpoint'] for r in reports):
                raise ValueError('invalid checker reports')
            reports = sorted(reports, key=lambda r: (r['cycle'], r['checkpoint']))
    except Exception as exc:
        return dict(base, oracleVerdict=oracle, checkerVerdict="error", status="error",
                    limitations=base["limitations"] + [f"checker error: {type(exc).__name__}"])
    if reports is None:
        verdict = "unobserved"
    else:
        verdict = "fail" if reports else "pass"
        base["observedDetectionRefs"] = [f"{r['checkpoint']}@{r['cycle']}" for r in reports]
    result = dict(base, oracleVerdict=oracle, checkerVerdict=verdict)
    if oracle == "not_applicable":
        if reports:
            result["limitations"] = base["limitations"] + ["report outside applicability; separate judgement required"]
        result["status"] = "not_applicable"
        return result
    if oracle == "unknown" or verdict == "unobserved" or not complete:
        status = "inconclusive"
    elif oracle == "conformant":
        status = "correct_accept" if verdict == "pass" else "false_positive"
        if verdict == "fail":
            result["firstMismatchRef"] = base["observedDetectionRefs"][0]
    else:
        result["firstMismatchRef"] = f"{mismatch['signal']}@{mismatch['cycle']}"
        if verdict != "fail":
            status = "false_negative"
        elif (expected and expected.get("cycle") == mismatch["cycle"] and
              expected.get("checkpoint") in ({"CP-OCC", "CP-RST"} if mismatch["signal"] == "occupancy" and
                  any(r["cycle"] == mismatch["cycle"] and r.get("rst_n", 1) == 0 for r in rows)
                  else {"CP-OCC"} if mismatch["signal"] == "occupancy" else {"CP-ACCEPT"})
              and reports and reports[0]['cycle'] == expected['cycle'] and any(
                r['cycle'] == expected['cycle'] and r['checkpoint'] == expected['checkpoint'] for r in reports)):
            status = "correct_reject"
        else:
            status = "false_negative"
            result["limitations"] = base["limitations"] + ["failure did not match intended checkpoint/cycle"]
    result["status"] = status
    return result


def summarize(results):
    """Normal and negative denominators stay separate; the detection rate is null."""
    out = {}
    for kind in ("normal", "negative"):
        items = [r for r in results if r["kind"] == kind]
        counts = Counter(r["status"] for r in items)
        out[kind] = dict(candidates=len(items), run=len(items) - counts["not_run"], counts=dict(counts))
    out["unresolved"] = sum(1 for r in results if r["status"] in ("false_negative", "false_positive", "error", "stale"))
    out["approvable"] = False
    out["detectionRate"] = None
    return out
