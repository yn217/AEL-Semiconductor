"""Regression execution/import rules (docs/63 9.2). In-memory Core; no schema change."""
import hashlib
import json
import math
import subprocess
import threading

STATUSES = {"queued", "running", "completed", "infra_error", "timeout", "canceled", "not_run"}


class Conflict(ValueError):
    pass


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def target_key(t):
    return json.dumps([t[k] for k in ("testRef", "profileId", "seed", "compileDigest", "runOptionsDigest")],
                      ensure_ascii=False, separators=(",", ":"))


class Regression:
    def __init__(self, plan, approved_seed_conventions=()):
        for k in ("id", "revision", "snapshotId", "requiredTargets"):
            if k not in plan:
                raise ValueError("plan missing " + k)
        self._plan = json.loads(json.dumps(plan))
        self.planDigest = digest(self._plan)
        self._targets = {target_key(t): t for t in self._plan["requiredTargets"]}
        if len(self._targets) != len(self._plan["requiredTargets"]):
            raise ValueError("duplicate target")
        self.seed_conventions = frozenset(approved_seed_conventions)
        self.attempts = []
        self._by_target = {}
        self._by_id = {}
        self.manifests = {}

    @property
    def plan(self):
        return json.loads(json.dumps(self._plan))

    @property
    def targets(self):
        return json.loads(json.dumps(self._targets))

    def queue(self):
        return [k for k in self._targets
                if k not in self._by_target or self._by_target[k][-1]["executionStatus"] == "not_run"]

    def start_attempt(self, key, retry_of=None, now=None):
        if key not in self._targets:
            raise ValueError("target not in frozen plan")
        prev = self._by_target.get(key, ())
        if retry_of is not None and (not isinstance(retry_of, str) or
                                     self._by_id.get(retry_of, {}).get("targetKey") != key):
            raise ValueError("retryOf not an attempt of this target")
        if prev and retry_of is None:
            raise ValueError("retry must reference retryOf")
        a = {"attemptId": "%s#%d" % (key, len(prev) + 1), "targetKey": key,
             "start": now, "executionStatus": "running", "diagnostics": []}
        if retry_of is not None:
            a["retryOf"] = retry_of
        self.attempts.append(a)
        self._by_target.setdefault(key, []).append(a)
        self._by_id[a["attemptId"]] = a
        return a

    def finish_attempt(self, attempt_id, status, exit_code=None, end=None):
        if status not in STATUSES - {"queued", "running"}:
            raise ValueError("invalid final status")
        a = self._by_id.get(attempt_id)
        if a is None:
            raise ValueError("unknown attempt")
        if a["executionStatus"] != "running":
            raise ValueError("attempt already finished")
        a.update(executionStatus=status, exitCode=exit_code, end=end)
        return a

    def import_manifest(self, manifest):
        if not isinstance(manifest, dict):
            raise ValueError("manifest must be an object")
        if "snapshotId" not in manifest or "revision" not in manifest:
            raise ValueError("manifest snapshotId and revision required")
        if manifest["snapshotId"] != self._plan["snapshotId"]:
            raise Conflict("manifest snapshot differs from plan")
        if manifest["revision"] != self._plan["revision"]:
            raise Conflict("manifest revision differs from plan")
        if "profileId" in manifest and "profileRefs" in self._plan and manifest["profileId"] not in self._plan["profileRefs"]:
            raise Conflict("manifest profile differs from plan")
        run_id = manifest.get("runId")
        if not isinstance(run_id, str) or not run_id:
            raise ValueError("runId required")
        d = digest(manifest)
        old = self.manifests.get(run_id)
        if old is None:
            self.manifests[run_id] = {"digest": d, "manifest": json.loads(json.dumps(manifest))}
            return "imported"
        if old["digest"] == d:
            return "unchanged"
        raise Conflict("runId %s already imported with a different digest" % run_id)

    def attempts_of(self, key):
        return list(self._by_target.get(key, ()))

    def combine_seeds(self, convention, results):
        """Only an approved convention (doc 24) may merge seeds; otherwise unknown."""
        if convention not in self.seed_conventions:
            return "unknown"
        return {"convention": convention, "seeds": sorted(results)}


def build_invocation(policy, argv, env, approved):
    if approved is not True:
        raise PermissionError("external run requires explicit approval")
    if not isinstance(argv, list) or not argv or not all(isinstance(x, str) for x in argv):
        raise ValueError("argv must be a non-empty list of strings")
    timeout, limit = policy.get("timeoutSec"), policy.get("maxOutputBytes")
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeoutSec required")
    if not isinstance(limit, int) or isinstance(limit, bool) or limit <= 0:
        raise ValueError("maxOutputBytes required")
    allow = set(policy.get("envAllowlist", ()))
    return {"argv": list(argv), "env": {k: v for k, v in env.items() if k in allow},
            "timeoutSec": timeout, "maxOutputBytes": limit}


def run_invocation(inv):
    """Returns (executionStatus, exitCode, output, truncated)."""
    try:
        p = subprocess.Popen(inv["argv"], env=inv["env"], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, shell=False)
    except OSError:
        return "infra_error", None, b"", False
    out, truncated = bytearray(), [False]
    def drain():
        with p.stdout as stream:
            while chunk := stream.read1(8192):
                remaining = inv["maxOutputBytes"] - len(out)
                out.extend(chunk[:remaining])
                if len(chunk) > remaining:
                    truncated[0] = True
    reader = threading.Thread(target=drain, daemon=True)
    reader.start()
    try:
        code = p.wait(timeout=inv["timeoutSec"])
        status = "completed"
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
        code, status = None, "timeout"
    # A descendant may retain the pipe; never wait indefinitely for it.
    reader.join(timeout=1)
    return status, code, bytes(out), truncated[0] or reader.is_alive()


def classify(attempt, compile_ok=None, checkpoints=None):
    """Separate categories; verification result is derived from checkpoint results only."""
    st = attempt.get("executionStatus")
    if st not in STATUSES:
        return "unknown"
    if st in ("queued", "running", "canceled", "not_run"):
        return st
    if st == "timeout":
        return "timeout"
    if st == "infra_error":
        return "infra_failure"
    if compile_ok is None:
        return "unknown"
    if compile_ok is False:
        return "compile_failure"
    if checkpoints and "fail" in checkpoints:
        return "verification_fail"
    if not checkpoints or any(c != "pass" for c in checkpoints):
        return "incomplete"
    return "pass" if attempt.get("exitCode") == 0 else "unknown"


def links(result):
    """Create bidirectional navigation edges only for references actually supplied."""
    ends = [(kind, result.get(key)) for kind, key in
            (("spec", "anchorRef"), ("code", "codeRef"), ("evidence", "runId"))]
    present = [dict(kind=k, ref=r) for k, r in ends if isinstance(r, str) and r.strip()]
    return [dict(source=a, target=b) for a in present for b in present if a != b]


def resolve_links(result, known_refs):
    edges = links(result)
    known = set(known_refs)
    unresolved = sorted({e["target"]["ref"] for e in edges if e["target"]["ref"] not in known})
    return dict(links=[e for e in edges if e["source"]["ref"] in known and e["target"]["ref"] in known],
                unresolved=unresolved)


def navigate(result, kind, ref, known_refs):
    """Ends reachable from one end (spec/code/evidence); dangling ends are reported, not returned."""
    origin = dict(kind=kind, ref=ref)
    edges = links(result)
    if not any(e["source"] == origin for e in edges):
        raise ValueError("no link from %s:%s" % (kind, ref))
    known = set(known_refs)
    targets = [e["target"] for e in edges if e["source"] == origin and e["target"]["ref"] in known]
    unresolved = sorted({e["target"]["ref"] for e in edges if e["source"] == origin and e["target"]["ref"] not in known})
    return dict(targets=targets, unresolved=unresolved)


def actual_results(attempts):
    """Return execution evidence eligible for actuals, without treating a run as a pass."""
    return [a for a in attempts if a.get("executionStatus") == "completed" and a.get("runId")
            and str(a.get("provenance", "")).strip().lower() in ("tool", "simulation", "actual")]
