"""PatternSignature normalization (docs/82 section 7.1).

Only normalization lives here. Classification beyond exact-hash match
(docs/82 7.2 onward) is out of scope; missing evidence yields "unknown".
"""
import hashlib
import json
import re

FIELDS = ("profileId", "scopeRef", "preconditionRefs", "stimulusSequence", "temporalRelations",
          "resourceRelations", "expectedChecks", "obligationRefs", "semanticVersion")
LIST_FIELDS = ("preconditionRefs", "stimulusSequence", "temporalRelations", "resourceRelations",
               "expectedChecks", "obligationRefs")
STRING_FIELDS = ("profileId", "scopeRef", "semanticVersion")
NATURAL_KEYS = ("text", "description", "naturalLanguage")
REF_KEYS = ("from", "to")
SYMMETRIC_KINDS = ("same_edge",)


def _is_ref_key(key):
    return key in REF_KEYS or key.endswith("Ref") or key.endswith("Refs")


def _collect_ids(value, ids):
    if isinstance(value, dict):
        if isinstance(value.get("id"), str) and value["id"] not in ids:
            ids[value["id"]] = "#%d" % len(ids)
        for child in value.values():
            _collect_ids(child, ids)
    elif isinstance(value, list):
        for child in value:
            _collect_ids(child, ids)


def _rewrite(value, ids, key=None):
    if isinstance(value, dict):
        out = {k: _rewrite(v, ids, k) for k, v in value.items() if k != "id"}
        if out.get("kind") in SYMMETRIC_KINDS and all(isinstance(out.get(k), str) for k in REF_KEYS):
            out["from"], out["to"] = sorted((out["from"], out["to"]))
        return out
    if isinstance(value, list):
        return [_rewrite(v, ids, key) for v in value]
    if isinstance(value, str) and key is not None and _is_ref_key(key):
        return ids.get(value, value)
    return value


def _search_text(value, parts):
    if isinstance(value, dict):
        for key, child in value.items():
            if key in NATURAL_KEYS and isinstance(child, str):
                parts.append(re.sub(r"\s+", " ", child).strip())
            else:
                _search_text(child, parts)
    elif isinstance(value, list):
        for child in value:
            _search_text(child, parts)


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _unknown(diagnostics):
    return dict(status="unknown", canonical=None, digest=None, searchKey=None, diagnostics=diagnostics)


def normalize_signature(signature):
    """Return {status, canonical, digest, searchKey, diagnostics}.

    status is "ok" or "unknown". Ordered arrays are never reordered; only
    same_edge relation endpoints are sorted. IDs are replaced by first-appearance
    labels. Natural-language text stays verbatim in the digest; its
    whitespace-normalized form goes only to searchKey (retrieval aid).
    """
    diagnostics = []
    if not isinstance(signature, dict):
        diagnostics.append("signature is not an object")
    else:
        for name in FIELDS:
            if name not in signature:
                diagnostics.append("missing field: " + name)
        for name in STRING_FIELDS:
            if name in signature and not (isinstance(signature[name], str) and signature[name]):
                diagnostics.append("invalid field: " + name)
        for name in LIST_FIELDS:
            if name in signature and not isinstance(signature[name], list):
                diagnostics.append("invalid field: " + name)
        for name in sorted(set(signature) - set(FIELDS)):
            diagnostics.append("unexpected field: " + name)
    if diagnostics:
        return _unknown(diagnostics)
    try:
        ids = {}
        for name in LIST_FIELDS:
            _collect_ids(signature[name], ids)
        canonical = {name: _rewrite(signature[name], ids, name) for name in FIELDS}
        text = _json(canonical)
    except (TypeError, ValueError) as error:
        return _unknown(["not canonicalizable: %s" % error])
    parts = []
    _search_text(signature, parts)
    return dict(status="ok", canonical=canonical,
                digest=hashlib.sha256(text.encode("utf-8")).hexdigest(),
                searchKey=" ".join(parts), diagnostics=[])


def compare_exact(left, right):
    """exact only on identical digests; otherwise unknown/not_exact, never a guess."""
    a, b = normalize_signature(left), normalize_signature(right)
    if a["status"] != "ok" or b["status"] != "ok":
        return dict(result="unknown", differingFields=[], diagnostics=a["diagnostics"] + b["diagnostics"])
    if a["digest"] == b["digest"]:
        return dict(result="exact", differingFields=[], diagnostics=[])
    diff = [n for n in FIELDS if a["canonical"][n] != b["canonical"][n]]
    return dict(result="not_exact", differingFields=diff, diagnostics=[])


# --- docs/82 v0.34 IP-independent oracle (docs/ip-independent-oracle-contract.md) ---
# Only the synchronous FIFO has numeric rules in the contract (sec. 3). Other IPs
# (async FIFO, AXI arbiter, L2 MSHR, NoC) are recognised but return "unknown":
# their event-level rules are TBD, so nothing is invented.
ORACLE_INPUT_FIELDS = ("fixtureId", "sourceDigest", "profileId", "initialState", "events",
                       "assumptions", "oracleVersion")
EVENT_FIELDS = ("domain", "edge", "phase", "inputs", "observedHandshake")
PHASES = ("pre", "sample", "post")
KNOWN_FIXTURES = ("sync_fifo", "async_fifo", "axi_write_arbiter", "l2_mshr", "noc")
SYNC_FIFO_PROFILE = "default"
SYNC_FIFO_DEPTH = 32


def _oracle_result(case_id, checkpoint, status, reason, expected=None, actual=None,
                   event_ref=None, env=False):
    return dict(caseId=case_id, checkpointId=checkpoint,
                requirementRefs=["ip-independent-oracle-contract#3"], expected=expected,
                actual=actual, status=status, reason=reason, eventRef=event_ref,
                environmentViolation=env)


def validate_oracle_input(oracle_input):
    """Return diagnostics; empty means structurally valid."""
    if not isinstance(oracle_input, dict):
        return ["OracleInput is not an object"]
    d = ["missing field: " + n for n in ORACLE_INPUT_FIELDS if n not in oracle_input]
    d += ["unexpected field: " + n for n in sorted(set(oracle_input) - set(ORACLE_INPUT_FIELDS))]
    if d:
        return d
    for n in ("fixtureId", "sourceDigest", "profileId", "oracleVersion"):
        if not (isinstance(oracle_input[n], str) and oracle_input[n]):
            d.append("invalid field: " + n)
    if not isinstance(oracle_input["events"], list):
        return d + ["invalid field: events"]
    for i, ev in enumerate(oracle_input["events"]):
        if not isinstance(ev, dict):
            d.append("event %d is not an object" % i)
            continue
        d += ["event %d missing field: %s" % (i, n) for n in EVENT_FIELDS if n not in ev]
        if "phase" in ev and ev["phase"] not in PHASES:
            d.append("event %d invalid phase" % i)
        for n in ("inputs", "observedHandshake"):
            if n in ev and not isinstance(ev[n], dict):
                d.append("event %d invalid field: %s" % (i, n))
    return d


def run_oracle(oracle_input):
    """Compute expectations from the spec only, then compare with observations.

    Returns {status, results, diagnostics}. status is "pass" only if every
    checkpoint passed; a partial pass is never promoted. Environment
    violations are flagged on a separate axis from status.
    """
    diag = validate_oracle_input(oracle_input)
    if diag:
        return dict(status="unknown", results=[], diagnostics=diag)
    fixture = oracle_input["fixtureId"]
    if fixture not in KNOWN_FIXTURES:
        return dict(status="unknown", results=[], diagnostics=["unknown fixtureId: " + fixture])
    if fixture != "sync_fifo":
        r = _oracle_result(fixture, "all", "unknown", "event-level rules are TBD in the contract; not executed")
        return dict(status="unknown", results=[r], diagnostics=[])
    return _sync_fifo(oracle_input)


def _check(checkpoint, expected, obs, ref):
    actual = {k: obs[k] for k in expected if k in obs}
    missing = [k for k in expected if k not in obs]
    if missing:
        return _oracle_result("sync_fifo", checkpoint, "unknown", "not observed: " + ",".join(missing),
                              expected, actual, ref)
    bad = [k for k in expected if obs[k] != expected[k]]
    if bad:
        return _oracle_result("sync_fifo", checkpoint, "fail", "mismatch: " + ",".join(bad),
                              expected, actual, ref)
    return _oracle_result("sync_fifo", checkpoint, "pass", "matched", expected, actual, ref)


def _sync_fifo(oracle_input):
    def stop(checkpoint, reason):
        return dict(status="unknown", results=[_oracle_result("sync_fifo", checkpoint, "unknown", reason)],
                    diagnostics=[])

    if oracle_input["profileId"] != SYNC_FIFO_PROFILE:
        return stop("profile", "only the default 32x8 profile is defined; other configurations are TBD")
    init = oracle_input["initialState"]
    if init == "reset":
        queue = []
    elif isinstance(init, dict) and isinstance(init.get("queue"), list) and len(init["queue"]) <= SYNC_FIFO_DEPTH:
        queue = list(init["queue"])
    else:
        return stop("initialState", "initialState is neither 'reset' nor a legal queue")
    results = []
    for i, ev in enumerate(oracle_input["events"]):
        if ev["phase"] != "sample":
            continue
        ref = "event:%d" % i
        inp, obs = ev["inputs"], ev["observedHandshake"]
        flags = [inp.get(n, False) for n in ("reset", "write", "read")]
        if not all(isinstance(f, bool) for f in flags):
            results.append(_oracle_result("sync_fifo", "inputs", "unknown", "non-boolean control input",
                                          event_ref=ref, env=True))
            break
        rst, wr, rd = flags
        if rst:
            queue = []
            results.append(_check("reset", dict(rd_valid=0, rd_data=0, count=0), obs, ref))
            continue
        # both acceptances derive from the pre-edge queue length, independently
        wr_ok = wr and len(queue) < SYNC_FIFO_DEPTH
        rd_ok = rd and len(queue) > 0
        exp = dict(write_accepted=wr_ok, read_accepted=rd_ok)
        if rd_ok:
            exp["rd_data"] = queue[0]
        if wr_ok and "wdata" not in inp:
            results.append(_oracle_result("sync_fifo", "accept", "unknown",
                                          "accepted write has no wdata; ledger cannot continue",
                                          exp, event_ref=ref, env=True))
            break
        results.append(_check("accept", exp, obs, ref))
        # ledger follows the expectation, never the observed (possibly wrong) acceptance
        if rd_ok:
            queue.pop(0)
        if wr_ok:
            queue.append(inp["wdata"])
        if "count" in obs:
            results.append(_check("count", dict(count=len(queue)), obs, ref))
    if not results:
        return dict(status="unknown", results=[], diagnostics=["no sample-phase events"])
    sts = {r["status"] for r in results}
    overall = "fail" if "fail" in sts else "unknown" if sts != {"pass"} else "pass"
    return dict(status=overall, results=results, diagnostics=[])
