"""Version-pinned adapters for the five existing specification-derived IP oracles.

Inputs are observed traces, never RTL-derived expectations. No simulator is run.
The native event format for each IP is retained rather than guessing conversions.
"""

from sael.project.resources import RESOURCE_ROOT
from functools import lru_cache
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from verification_pattern_detail import SyncFifoOracle

ROOT = RESOURCE_ROOT
VERSION = "ip-oracle-v1"
SPECS = {
    "sync_fifo": ("examples/sync_fifo/specs/fifo.md", None),
    "async_fifo": ("examples/async_fifo/specs/async_fifo.md", "tests/reference/async_fifo_oracle.py"),
    "axi_write_arbiter": ("examples/axi_write_arbiter/specs/axi_write_arbiter.md",
                          "examples/axi_write_arbiter/verif/axi_write_arbiter_oracle.py"),
    "l2_mshr": ("examples/l2_mshr/specs/l2_mshr.md", "tests/reference/l2_mshr_oracle.py"),
    "noc_credit": ("examples/noc_credit/specs/noc_credit.md", "tests/reference/noc_credit_oracle.py"),
}


def source_digest(ip):
    return sha256((ROOT / SPECS[ip][0]).read_bytes()).hexdigest()


def run_pinned_oracle(request, *, snapshot_id, profile_id):
    """Evaluate an explicitly pinned trace. Native event payloads remain IP-specific."""
    def unknown(reason):
        return dict(status="unknown", reason=reason, results=[], environmentViolations=[])

    if not isinstance(request, dict) or not snapshot_id or not profile_id:
        return unknown("pinned snapshot and profile required")
    if (request.get("snapshotId"), request.get("profileId")) != (snapshot_id, profile_id):
        return unknown("snapshot or profile mismatch")
    required = request.get("requiredCheckpointIds")
    if (not isinstance(required, list) or not required or not all(isinstance(x, str) and x for x in required)
            or len(set(required)) != len(required)):
        return unknown("explicit unique required checkpoints needed")
    events = request.get("events")
    if not isinstance(events, list) or len(events) > 10000:
        return unknown("invalid or oversized trace")
    last_edges = {}
    for event in events:
        if (not isinstance(event, dict) or not isinstance(event.get("domain"), str)
                or not event["domain"] or type(event.get("edge")) is not int or event["edge"] < 0
                or event.get("phase") != "post"
                or not isinstance(event.get("native"), dict)):
            return unknown("native oracle requires domain, nonnegative edge and post phase")
        domain, edge = event["domain"], event["edge"]
        if edge <= last_edges.get(domain, -1):
            return unknown("events must advance within each domain")
        last_edges[domain] = edge
    result = run_oracle(dict(request, events=[e["native"] for e in events]))
    states = {}
    for row in result["results"]:
        key = row.get("checkpointId", row.get("checkpoint", row.get("requirementRef")))
        if key in required:
            states.setdefault(key, []).append(row.get("status"))
    missing = [key for key in required if key not in states]
    if result["status"] == "pass" and (missing or any(s != "pass" for rows in states.values() for s in rows)):
        result = dict(result, status="unknown", reason="required checkpoints not all observed")
    return dict(result, snapshotId=snapshot_id, profileId=profile_id, missingCheckpoints=missing)


@lru_cache(maxsize=4)
def _module(ip):
    spec = spec_from_file_location("sael_ip_oracle_" + ip, ROOT / SPECS[ip][1])
    mod = module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_oracle(request):
    """Return checked observations and environment findings separately. Reject stale inputs."""
    ip = request.get("fixtureId")
    def unknown(reason):
        return {"status": "unknown", "reason": reason, "results": [], "environmentViolations": []}
    if ip not in SPECS:
        return unknown("unsupported fixture")
    if request.get("profileId") != "default" or request.get("oracleVersion") != VERSION:
        return unknown("unsupported profile or oracle version")
    if request.get("sourceDigest") != source_digest(ip):
        return unknown("source digest mismatch")
    if request.get("initialState") != {"kind": "reset"}:
        return unknown("reset prefix required; local state is not established")
    events = request.get("events")
    if not isinstance(events, list) or not events:
        return {"status": "not_run", "reason": "no events", "results": [], "environmentViolations": []}
    results, env = [], []
    try:
        if ip == "sync_fifo":
            if events[0].get("reset") is not True:
                return unknown("reset must be first")
            oracle = SyncFifoOracle(depth=8)
            for i, e in enumerate(events):
                results.extend(oracle.step(i, e["reset"], e["wr_req"], e["wr_data"], e["rd_req"], e["observed"]))
        elif ip == "async_fifo":
            if events[0].get("d") != "x" or events[0].get("level") != 0:
                return unknown("reset must be first")
            oracle = _module(ip).Oracle()
            oracle.run(events)
            env = [f for f in oracle.findings if f[0] == "environment_violation"]
            results = [{"status": f[0], "requirementRef": f[1], "reason": f[2], "eventRef": f[3]}
                       for f in oracle.findings if f[0] != "environment_violation"]
            if not results and any(oracle.checked.get(k, 0) for k in ("FW", "FR", "reset")):
                results = [{"status": oracle.verdict(), "checked": oracle.checked}]
        elif ip == "axi_write_arbiter":
            if events[0].get("rst_n") != 0:
                return unknown("reset must be first")
            oracle = _module(ip).Oracle()
            results, env = oracle.run(events), oracle.violations
        elif ip == "l2_mshr":
            if events[0].get("rst_n") != 0:
                return unknown("reset must be first")
            oracle = _module(ip).Oracle()
            for i, e in enumerate(events):
                oracle.step(i, e)
            results = oracle.results
            env = [r for r in results if r.get("environmentViolation")]
        else:
            if events[0].get("rst_n") != 0:
                return unknown("reset must be first")
            results, env = _module(ip).run({"id": request.get("caseId", ip), "events": events,
                                            "reqs": ["REQ-NOC-001", "REQ-NOC-002", "REQ-NOC-003",
                                                     "REQ-NOC-004", "REQ-NOC-005", "REQ-NOC-006"]})
    except (KeyError, TypeError, ValueError, IndexError):
        return unknown("malformed or unsupported event")
    states = {r.get("status") for r in results}
    status = ("fail" if "fail" in states else "unknown" if env or "unknown" in states or not states
              else "pass" if states == {"pass"} else "unknown")
    return {"status": status, "results": results, "environmentViolations": env,
            "oracleVersion": VERSION, "sourceDigest": request["sourceDigest"],
            "limitation": "observed checkpoints only; no RTL execution or gold approval"}


_TRACE_OBSERVATIONS = {
    "sync_fifo": {"observed"},
    "async_fifo": {"full", "empty", "accept", "gray", "valid", "rdata"},
    "axi_write_arbiter": {"s_awready", "m_awvalid", "m_aw", "s_wready", "m_wvalid", "m_w",
                          "s_bvalid", "s_bid", "s_bresp", "m_bready"},
    "l2_mshr": {"req_ready", "mem_hs", "resp_hs", "mem_out", "resp_out", "mem_bank", "refill_violation"},
    "noc_credit": {"accept", "post_credit", "post_violation"},
}


def _stimulus_trace(request):
    """Keep every field except explicitly known observations. Unknown fields stay pinned."""
    fields = _TRACE_OBSERVATIONS.get(request.get("fixtureId"))
    events = request.get("events")
    if fields is None or not isinstance(events, list) or not all(isinstance(e, dict) for e in events):
        raise ValueError("trace pair requires supported native event objects")
    return [{key: value for key, value in event.items() if key not in fields} for event in events]


def assess_trace_pair(baseline, mutant, intended):
    """Check sensitivity to an injected trace fault, without claiming an RTL mutation run."""
    for field in ("fixtureId", "profileId", "sourceDigest", "oracleVersion", "initialState"):
        if baseline.get(field) != mutant.get(field):
            raise ValueError("trace pair context differs: " + field)
    if _stimulus_trace(baseline) != _stimulus_trace(mutant):
        raise ValueError("trace pair stimulus differs")
    normal, fault = run_oracle(baseline), run_oracle(mutant)
    failed = {r.get("checkpointId", r.get("checkpoint", r.get("requirementRef")))
              for r in fault["results"] if r.get("status") == "fail"}
    if normal["status"] != "pass":
        status = "invalid" if normal["status"] == "fail" else "unknown"
    elif fault["environmentViolations"] or fault["status"] in ("unknown", "not_run"):
        status = "unknown"
    elif fault["status"] == "fail" and set(intended) & failed:
        status = "detected"
    else:
        status = "not_detected"
    return {"status": status, "failedCheckers": sorted(x for x in failed if x is not None),
            "baseline": normal, "mutant": fault, "rtlMutationResult": "not_run"}
