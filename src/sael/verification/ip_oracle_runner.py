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
            results, env = _module(ip).run({"id": request.get("caseId", ip), "events": events})
    except (KeyError, TypeError, ValueError, IndexError):
        return unknown("malformed or unsupported event")
    states = {r.get("status") for r in results}
    status = ("fail" if "fail" in states else "unknown" if env or "unknown" in states or not states
              else "pass" if states == {"pass"} else "unknown")
    return {"status": status, "results": results, "environmentViolations": env,
            "oracleVersion": VERSION, "sourceDigest": request["sourceDigest"],
            "limitation": "observed checkpoints only; no RTL execution or gold approval"}


def assess_trace_pair(baseline, mutant, intended):
    """Check sensitivity to an injected trace fault, without claiming an RTL mutation run."""
    for field in ("fixtureId", "profileId", "sourceDigest", "oracleVersion", "initialState"):
        if baseline.get(field) != mutant.get(field):
            raise ValueError("trace pair context differs: " + field)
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
