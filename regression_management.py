"""Regression execution/import rules (docs/63 9.2). In-memory Core; no schema change."""
import hashlib
import json
import subprocess

STATUSES = {"queued", "running", "completed", "infra_error", "timeout", "canceled", "not_run"}


class Conflict(ValueError):
    pass


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def target_key(t):
    return "|".join(str(t[k]) for k in ("testRef", "profileId", "seed", "compileDigest", "runOptionsDigest"))


class Regression:
    def __init__(self, plan, approved_seed_conventions=()):
        for k in ("id", "revision", "snapshotId", "requiredTargets"):
            if k not in plan:
                raise ValueError("plan missing " + k)
        self.plan = json.loads(json.dumps(plan))
        self.planDigest = digest(self.plan)
        self.targets = {target_key(t): t for t in self.plan["requiredTargets"]}
        if len(self.targets) != len(self.plan["requiredTargets"]):
            raise ValueError("duplicate target")
        self.seed_conventions = frozenset(approved_seed_conventions)
        self.attempts = []
        self.manifests = {}

    def queue(self):
        started = {a["targetKey"] for a in self.attempts}
        return [k for k in self.targets if k not in started]

    def start_attempt(self, key, retry_of=None, now=None):
        if key not in self.targets:
            raise ValueError("target not in frozen plan")
        prev = [a for a in self.attempts if a["targetKey"] == key]
        if retry_of is not None and not any(a["attemptId"] == retry_of for a in prev):
            raise ValueError("retryOf not an attempt of this target")
        if prev and retry_of is None:
            raise ValueError("retry must reference retryOf")
        a = {"attemptId": "%s#%d" % (key, len(prev) + 1), "targetKey": key, "retryOf": retry_of,
             "start": now, "executionStatus": "running", "diagnostics": []}
        self.attempts.append(a)
        return a

    def finish_attempt(self, attempt_id, status, exit_code=None, end=None):
        if status not in STATUSES - {"queued", "running"}:
            raise ValueError("invalid final status")
        a = next(x for x in self.attempts if x["attemptId"] == attempt_id)
        if a["executionStatus"] != "running":
            raise ValueError("attempt already finished")
        a.update(executionStatus=status, exitCode=exit_code, end=end)
        return a

    def import_manifest(self, manifest):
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
        return [a for a in self.attempts if a["targetKey"] == key]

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
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
        raise ValueError("timeoutSec required")
    if not isinstance(limit, int) or isinstance(limit, bool) or limit <= 0:
        raise ValueError("maxOutputBytes required")
    allow = set(policy.get("envAllowlist", ()))
    return {"argv": list(argv), "env": {k: v for k, v in env.items() if k in allow},
            "timeoutSec": timeout, "maxOutputBytes": limit}


def run_invocation(inv):
    """Returns (executionStatus, exitCode, output, truncated)."""
    try:
        p = subprocess.run(inv["argv"], env=inv["env"], capture_output=True, timeout=inv["timeoutSec"], shell=False)
    except subprocess.TimeoutExpired:
        return "timeout", None, b"", False
    except OSError:
        return "infra_error", None, b"", False
    out = p.stdout + p.stderr
    return "completed", p.returncode, out[:inv["maxOutputBytes"]], len(out) > inv["maxOutputBytes"]


def classify(attempt, compile_ok=None, checkpoints=None):
    """Separate categories; verification result is derived from checkpoint results only."""
    st = attempt["executionStatus"]
    if st in ("queued", "running", "canceled", "not_run"):
        return st
    if st in ("infra_error", "timeout"):
        return "infra_failure"
    if compile_ok is None:
        return "unknown"
    if compile_ok is False:
        return "compile_failure"
    if not checkpoints or any(c not in ("pass", "fail") for c in checkpoints):
        return "incomplete"
    if "fail" in checkpoints:
        return "verification_fail"
    return "pass" if attempt.get("exitCode") == 0 else "verification_fail"
