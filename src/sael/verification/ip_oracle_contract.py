"""Local specification transitions for docs/82 v0.34.

Local states are assumptions supplied by the caller, never proof of reachability.
Use ip_oracle_runner for reset-prefixed native traces. These checks do not run
RTL, validate physical CDC, approve gold, or change source files.
"""
import json
import re
from hashlib import sha256

from .ip_oracle_runner import ROOT, SPECS, source_digest

LOCAL_VERSION = "ip-local-v1"


def _bit(value):
    if type(value) not in (bool, int) or value not in (0, 1):
        raise ValueError("binary value required")
    return bool(value)


def _integer(value, lo, hi):
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError("integer outside supported range")
    return value


def _fifo(state, inp):
    data = list(state["queue"])
    if len(data) > 8:
        raise ValueError("invalid queue")
    if _bit(inp["reset"]):
        return dict(wrAccept=False, rdAccept=False, queue=[], wptr=0, rptr=0, rdValid=False, rdData=0)
    w = _bit(inp["wr"]) and len(data) < 8
    r = _bit(inp["rd"]) and bool(data)
    wptr = _integer(state["wptr"], 0, 7)
    rptr = _integer(state["rptr"], 0, 7)
    rd_data = data.pop(0) if r else state["rdData"]
    if w:
        data.append(inp["data"])
    return dict(wrAccept=w, rdAccept=r, queue=data, wptr=(wptr + w) % 8,
                rptr=(rptr + r) % 8, rdValid=r, rdData=rd_data)


def _async(state, inp):
    operation = inp.get("operation")
    if operation == "receiver_sample":
        history = [_integer(g, 0, 15) for g in state["sentGray"]]
        if not history or any((a ^ b).bit_count() != 1 for a, b in zip(history, history[1:])):
            raise ValueError("sender history must contain single-bit transitions")
        before, after = (_integer(inp[k], 0, 15) for k in ("before", "after"))
        before_edges = [i for i, gray in enumerate(history) if gray == before]
        after_edges = [i for i, gray in enumerate(history) if gray == after]
        if not before_edges or not after_edges or max(after_edges) < min(before_edges):
            raise ValueError("sample order not supported by sender history")
        if max(before_edges) > min(after_edges):
            raise ValueError("sample order ambiguous across pointer wrap")
        return dict(sampleChangedBits=(before ^ after).bit_count(), receiverOneBitRequired=False)
    if operation == "sync_structure":
        stages = _integer(state["stages"], 1, 16)
        first_used = _bit(inp["firstStageFunctionalUse"])
        return dict(structuralViolation=stages != 2 or first_used)
    if operation == "traffic_gate":
        return dict(trafficAllowed=_bit(inp["writeReady"]) and _bit(inp["readReady"]))
    if operation == "simultaneous":
        queue = [_integer(v, 0, (1 << 32) - 1) for v in state["queue"]]
        if len(queue) > 8:
            raise ValueError("invalid queue")
        wr = _bit(inp["writeReady"]) and _bit(inp["writeRequest"]) and not _bit(inp["full"])
        rd = _bit(inp["readReady"]) and _bit(inp["readRequest"]) and not _bit(inp["empty"])
        if wr and len(queue) == 8 or rd and not queue:
            raise ValueError("environment: acceptance inconsistent with global queue")
        data = queue.pop(0) if rd else None
        if wr:
            queue.append(_integer(inp["writeData"], 0, (1 << 32) - 1))
        return dict(wrAccept=wr, rdAccept=rd, rdData=data, queue=queue)
    if operation is not None:
        raise ValueError("unsupported asynchronous operation")
    domain = inp["domain"]
    if domain not in ("write", "read"):
        raise ValueError("one local domain required")
    ready, req, flag = (_bit(inp[k]) for k in ("ready", "request", "fullOrEmpty"))
    accept = ready and req and not flag
    ptr = _integer(state["pointer"], 0, 15)
    nxt = (ptr + accept) % 16
    gray = lambda n: n ^ (n >> 1)
    return dict(accept=accept, pointer=nxt, gray=gray(nxt),
                grayChangedBits=(gray(ptr) ^ gray(nxt)).bit_count())


def _axi(state, inp):
    if inp.get("operation") == "routing":
        if _bit(inp.get("reset", False)):
            return dict(awReady=[False, False], wReady=[False, False], bValid=[False, False],
                        targetAwValid=False, targetAwPayload=None, targetWValid=False, targetBReady=False)
        phase = state["phase"]
        if phase not in ("IDLE", "AW_PENDING", "WRITE", "RESP"):
            raise ValueError("unsupported phase")
        owner = None if phase == "IDLE" else _integer(state["owner"], 0, 1)
        aw_ready, w_ready, b_valid = [False, False], [False, False], [False, False]
        target_aw_valid = phase == "AW_PENDING"
        target_w_valid = target_b_ready = False
        if phase == "IDLE":
            valid = [_bit(v) for v in inp["awValid"]]
            if len(valid) != 2:
                raise ValueError("two inputs required")
            pointer = _integer(state["pointer"], 0, 1)
            winner = pointer if valid[pointer] else 1 - pointer if valid[1 - pointer] else None
            if winner is not None and _bit(inp["awAcceptEnable"]):
                aw_ready[winner] = True
        elif phase == "WRITE":
            target_w_valid = _bit(inp["wValid"])
            w_ready[owner] = _bit(inp["wReady"])
        elif phase == "RESP":
            b_valid[owner] = _bit(inp["bValid"])
            target_b_ready = _bit(inp["bReady"])
        return dict(awReady=aw_ready, wReady=w_ready, bValid=b_valid, targetAwValid=target_aw_valid,
                    targetAwPayload=state["awPayload"] if target_aw_valid else None,
                    targetWValid=target_w_valid, targetBReady=target_b_ready)
    if inp.get("operation") is not None:
        raise ValueError("unsupported AXI operation")
    if _bit(inp["reset"]):
        return dict(awReady=[False, False], owner=None, phase="IDLE", beats=0, pointer=0)
    phase = state["phase"]
    if phase not in ("IDLE", "AW_PENDING", "WRITE", "RESP"):
        raise ValueError("unsupported phase")
    owner = state["owner"]
    pointer = _integer(state["pointer"], 0, 1)
    beats = _integer(state["beats"], 0, 256)
    ready = [False, False]
    if phase == "IDLE":
        valid = [_bit(v) for v in inp["awValid"]]
        if len(valid) != 2:
            raise ValueError("two inputs required")
        winner = pointer if valid[pointer] else 1 - pointer if valid[1 - pointer] else None
        if winner is not None and _bit(inp["awAcceptEnable"]):
            ready[winner], owner, phase = True, winner, "AW_PENDING"
    elif phase == "AW_PENDING":
        if _bit(inp["targetAwReady"]):
            phase = "WRITE"
    elif phase == "WRITE":
        if _bit(inp["wValid"]) and _bit(inp["wReady"]):
            length = _integer(state["length"], 1, 256)
            if beats >= length:
                raise ValueError("invalid local beat count")
            last = _bit(inp["wLast"])
            if last != (beats + 1 == length):
                raise ValueError("environment: LEN/LAST mismatch; recovery undefined")
            beats += 1
            if last:
                phase = "RESP"
    elif _bit(inp["bValid"]) and _bit(inp["bReady"]):
        if inp["bId"] != state["awId"]:
            raise ValueError("environment: BID mismatch; recovery undefined")
        pointer, owner, phase, beats = 1 - _integer(owner, 0, 1), None, "IDLE", 0
    return dict(awReady=ready, owner=owner, phase=phase, beats=beats, pointer=pointer)


def _mshr(state, inp):
    if inp.get("operation") == "stall_hold":
        held = state["held"]
        if held["channel"] not in ("memory", "response"):
            raise ValueError("unsupported held channel")
        ready = _bit(inp["ready"])
        return dict(valid=True, selectedEntry=_integer(held["entry"], 0, 3),
                    payload=held["payload"], heldAfter=None if ready else held)
    if inp.get("operation") == "transition":
        entries = []
        for raw in state["entries"]:
            phase = raw["phase"]
            if phase not in ("FREE", "WAIT_REFILL", "RESPOND"):
                raise ValueError("unsupported entry phase")
            entries.append(dict(phase=phase, line=raw.get("line"), waiters=list(raw.get("waiters", [])),
                                sent=_bit(raw.get("sent", False)), data=raw.get("data")))
        if len(entries) != 4:
            raise ValueError("four entries required")
        active_lines = [e["line"] for e in entries if e["phase"] != "FREE"]
        if len(set(active_lines)) != len(active_lines) or any(
                len(e["waiters"]) > 2 for e in entries):
            raise ValueError("invalid local entry state")
        # All decisions use pre-state, including a response that frees an entry.
        line = inp.get("line")
        decision = _mshr(state, {"line": line})["requestDecision"] if line is not None else None
        target = next((i for i, e in enumerate(entries) if e["phase"] != "FREE" and e["line"] == line), None)
        free = next((i for i, e in enumerate(entries) if e["phase"] == "FREE"), None)
        refill = inp.get("refill")
        refill_index = None
        if refill is not None:
            refill_index = next((i for i, e in enumerate(entries) if e["line"] == refill["line"]
                                 and e["phase"] == "WAIT_REFILL" and e["sent"]), None)
            if refill_index is None:
                raise ValueError("environment: refill has no sent waiting entry")
        response = inp.get("responseEntry")
        if response is not None:
            response = _integer(response, 0, 3)
            if entries[response]["phase"] != "RESPOND" or not entries[response]["waiters"]:
                raise ValueError("environment: response has no pending waiter")
        if decision == "allocate":
            entries[free] = dict(phase="WAIT_REFILL", line=line, waiters=[inp["requestId"]], sent=False, data=None)
        elif decision == "merge":
            entries[target]["waiters"].append(inp["requestId"])
        if refill_index is not None:
            entries[refill_index].update(phase="RESPOND", data=refill["data"])
        if response is not None:
            entries[response]["waiters"].pop(0)
            if not entries[response]["waiters"]:
                entries[response] = dict(phase="FREE", line=None, waiters=[], sent=False, data=None)
        index = _integer(inp["inspectEntry"], 0, 3)
        entry = entries[index]
        return dict(requestDecision=decision, entry=entry,
                    commandNeeded=entry["phase"] == "WAIT_REFILL" and not entry["sent"])
    if inp.get("operation") is not None:
        raise ValueError("unsupported MSHR operation")
    entries = state["entries"]
    if len(entries) != 4:
        raise ValueError("four entries required")
    line = inp["line"]
    if type(line) is not int or line < 0:
        raise ValueError("line address required")
    hits = [e for e in entries if e["phase"] != "FREE" and e["line"] == line]
    if len(hits) > 1:
        raise ValueError("invalid local state: duplicate line")
    if hits:
        entry = hits[0]
        if entry["phase"] not in ("WAIT_REFILL", "RESPOND"):
            raise ValueError("unsupported entry phase")
        decision = "merge" if entry["phase"] == "WAIT_REFILL" and len(entry["waiters"]) < 2 else "stall"
    else:
        decision = "allocate" if any(e["phase"] == "FREE" for e in entries) else "stall"
    # Decisions use only pre-state, including when a response frees an entry.
    return dict(requestDecision=decision)


def _noc(state, inp):
    credits = [_integer(c, 0, 4) for c in state["credits"]]
    if len(credits) != 2:
        raise ValueError("two VCs required")
    if _bit(inp["reset"]):
        return dict(credits=[4, 4], owner=None)
    owner = state["owner"]
    if "offer" in inp:
        offer = inp["offer"]
        vc = _integer(offer["vc"], 0, 1)
        flit = offer["flit"]
        sender = offer["sender"]
        if flit not in ("head", "body", "tail", "single"):
            raise ValueError("unsupported flit")
        eligible = credits[vc] > 0 and (owner == sender if owner is not None else flit in ("head", "single"))
        sent = [False, False]
        sent[vc] = eligible and _bit(offer["ready"])
    else:
        # Arithmetic vector: the caller supplies accepted sends as a local assumption.
        sent = [_bit(v) for v in inp["sent"]]
    returned = [_bit(v) for v in inp["returned"]]
    if len(sent) != 2 or len(returned) != 2 or sum(sent) > 1:
        raise ValueError("environment: invalid credit events")
    if any(s and c == 0 for c, s in zip(credits, sent)):
        raise ValueError("send at zero credit is prohibited; recovery undefined")
    if any(c - s + r > 4 for c, s, r in zip(credits, sent, returned)):
        raise ValueError("environment: credit violation; recovery undefined")
    if any(sent):
        flit = inp["offer"]["flit"] if "offer" in inp else inp["flit"]
        if flit not in ("head", "body", "tail", "single"):
            raise ValueError("unsupported flit")
        if flit == "head":
            owner = inp["offer"]["sender"] if "offer" in inp else inp["sender"]
        elif flit in ("tail", "single"):
            owner = None
    result = dict(credits=[c - s + r for c, s, r in zip(credits, sent, returned)], owner=owner)
    if "offer" in inp:
        result["sent"] = sent
    return result


_RULES = {
    "sync_fifo": (_fifo, ["REQ-FIFO-001", "REQ-FIFO-002", "REQ-FIFO-003", "REQ-FIFO-004",
                          "REQ-FIFO-005", "REQ-FIFO-006", "REQ-FIFO-007", "REQ-FIFO-008"]),
    "async_fifo": (_async, ["REQ-AF-001", "REQ-AF-002"]),
    "axi_write_arbiter": (_axi, ["REQ-AWA-001", "REQ-AWA-002", "REQ-AWA-003", "REQ-AWA-004", "REQ-AWA-005", "REQ-AWA-006", "REQ-AWA-007"]),
    "l2_mshr": (_mshr, ["REQ-MSHR-001", "REQ-MSHR-002", "REQ-MSHR-003", "REQ-MSHR-006"]),
    "noc_credit": (_noc, ["REQ-NOC-001", "REQ-NOC-002", "REQ-NOC-004", "REQ-NOC-005"]),
}


def scenario_inventory():
    """Read review candidates and verify their requirement links against source text.

    The prose scenarios are not executable event vectors or independently
    approved gold. A source link does not establish either property.
    """
    catalog = json.loads((ROOT / "tests/contracts/ip-oracle-scenarios.json").read_text(encoding="utf8"))
    seen, entries, sources = set(), [], {}
    for case in catalog["cases"]:
        ip, case_id = case["ip"], case["id"]
        if ip not in SPECS or case_id in seen:
            raise ValueError("unknown IP or duplicate scenario: " + case_id)
        seen.add(case_id)
        if ip not in sources:
            raw = (ROOT / SPECS[ip][0]).read_bytes()
            text_digest = sha256(raw.replace(b"\r\n", b"\n")).hexdigest()
            sources[ip] = (raw.decode("utf8"), sha256(raw).hexdigest(), text_digest)
        source, digest, text_digest = sources[ip]
        refs = case["requirementRefs"]
        if not refs or any(not re.search(r"(?<![\w-])" + re.escape(ref) + r"(?![\w-])", source) for ref in refs):
            raise ValueError("unresolved requirement reference: " + case_id)
        entries.append(dict(case, sourceDigest=digest,
                            sourceBaselineDigest=catalog["sourceTextDigests"].get(ip),
                            sourceMatchesBaseline=text_digest == catalog["sourceTextDigests"].get(ip),
                            executionStatus="not_run",
                            goldApproval="unapproved", integrationStatus="not_integrated"))
    return entries


def _same_observation(actual, expected):
    if type(expected) is bool:
        return type(actual) in (bool, int) and actual in (0, 1) and bool(actual) == expected
    if isinstance(expected, list):
        return (isinstance(actual, list) and len(actual) == len(expected)
                and all(_same_observation(a, e) for a, e in zip(actual, expected)))
    return type(actual) is type(expected) and actual == expected


def evaluate_local(request):
    """Compare a single explicitly local transition with post observations.

    Unknown fields or missing observations never become passes. Environment
    violations are reported separately and have no inferred recovery.
    """
    def unknown(reason, environment=False):
        return dict(status="unknown", reason=reason, results=[],
                    environmentViolations=[reason] if environment else [], rtlMutationResult="not_run")

    if not isinstance(request, dict):
        return unknown("request must be an object")
    ip = request.get("fixtureId")
    if not isinstance(ip, str) or ip not in _RULES or ip not in SPECS:
        return unknown("unsupported fixture")
    if request.get("profileId") != "default" or request.get("oracleVersion") != LOCAL_VERSION:
        return unknown("unsupported profile or oracle version")
    if request.get("sourceDigest") != source_digest(ip):
        return unknown("source digest mismatch")
    initial, event = request.get("initialState"), request.get("event")
    if (not isinstance(initial, dict) or initial.get("kind") != "local" or
            not isinstance(event, dict) or event.get("phase") != "post" or
            not isinstance(event.get("domain"), str) or not event["domain"] or "edge" not in event):
        return unknown("explicit local state and post edge required")
    try:
        rule, refs = _RULES[ip]
        expected = rule(initial["state"], event["inputs"])
    except (KeyError, TypeError, ValueError, IndexError) as error:
        reason = str(error)
        return unknown(reason, reason.startswith("environment:"))
    observed = event.get("observed", {})
    if not isinstance(observed, dict):
        return unknown("observations must be an object")
    results = []
    for key, value in expected.items():
        actual = observed.get(key)
        status = "unknown" if key not in observed else "pass" if _same_observation(actual, value) else "fail"
        results.append(dict(caseId=request.get("caseId"), checkpointId=key, requirementRefs=refs,
                            expected=value, actual=actual, status=status, eventRef=event["edge"],
                            reason="not observed" if status == "unknown" else "local transition comparison"))
    states = {r["status"] for r in results}
    status = "fail" if "fail" in states else "unknown" if "unknown" in states else "pass"
    return dict(status=status, results=results, environmentViolations=[], rtlMutationResult="not_run",
                reachability="not_established", oracleVersion=LOCAL_VERSION)
