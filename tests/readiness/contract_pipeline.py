"""Connects runner-plan preflight, isolated run, case comparison, sealed manifest and publication.
Candidate evidence only: nothing here grants formal execution or product acceptance."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import contract_runner_plan as crp  # noqa: E402
from contract_execution import build_manifest, evaluate_cases, run_attempt, sha256, verify_manifest  # noqa: E402


def _canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _input_digest(runner):
    pairs = sorted([[runner["path"], runner["blob"]]] + [[i["path"], i["blob"]] for i in runner["inputs"]])
    return sha256(_canon(pairs))


def execute_plan(plan, *, run_id, store, checkout, baseline_commit, baseline_blobs, expected_runners,
                 expectations=None, observe=None, resolve_argv=lambda argv: argv,
                 max_output_bytes=1 << 20, work_root=None):
    """expectations: {runnerPath: (plannedCaseIds, {caseId: expectedValue})} fixed before the run.
    observe(runnerPath, result) returns [{caseId, actual}] or None when the runner has no case output."""
    expectations = expectations or {}
    pre = crp.validate_plan(plan, baseline_commit=baseline_commit, baseline_blobs=baseline_blobs,
                            expected_runners=expected_runners, checkout_root=checkout)
    if not pre["formatValid"]:
        return {"preflight": pre, "attempts": []}

    by_path = {r["path"]: r for r in plan["runners"]}
    plan_digest = sha256(_canon(plan))
    env_digest = sha256(_canon({"python": sys.version, "platform": sys.platform}))
    blocked_all = bool(pre["errors"])
    order = sorted(by_path) if blocked_all else pre["executionOrder"]
    outcome = {}
    attempts = []

    for index, path in enumerate(order, 1):
        runner = by_path[path]
        planned, expected = expectations.get(path, ([], {}))
        argv = list(runner["argv"])
        blocked = blocked_all or any(outcome.get(d) != "pass" for d in runner["dependsOnRunners"])
        started_at = None
        if blocked:
            result = {"terminationReason": "blocked", "executionStatus": "blocked", "exitCode": None,
                      "truncated": False, "stdout": b"", "stderr": b"", "durationMs": 0}
            verdict, per = "blocked", {}
        else:
            argv = resolve_argv(argv)
            started_at = _now()
            result = run_attempt(argv, checkout, runner["timeoutMs"], max_output_bytes, work_root)
            if result["executionStatus"] == "blocked":
                verdict, per = "blocked", {}
            else:
                observed = observe(path, result) if observe else None
                verdict, per = evaluate_cases(planned, expected, observed)
                if result["terminationReason"] != "normal_exit":
                    verdict = "fail" if result["terminationReason"] == "nonzero_exit" else "error"
        outcome[path] = verdict

        attempt_id = f"{run_id}-{index:03d}"
        fields = {
            "schemaVersion": "0.99j", "runId": run_id, "attemptId": attempt_id, "runnerId": path,
            "baselineCommit": baseline_commit, "runnerBlob": runner["blob"], "planDigest": plan_digest,
            "inputManifestDigest": _input_digest(runner), "environmentDigest": env_digest,
            "oracleDigest": None, "isolationProfileId": None, "argv": argv, "cwd": ".",
            "timeoutMs": runner["timeoutMs"], "seed": None, "startedAt": started_at, "endedAt": _now(),
            "durationMs": result["durationMs"], "terminationReason": result["terminationReason"],
            "exitCode": result["exitCode"], "truncated": result["truncated"],
            "executionStatus": result["executionStatus"], "evidenceClass": "L1",
            "executionMode": "investigation"}
        artifacts = {"stdout": ("stdout", result["stdout"], not result["truncated"], "restricted"),
                     "stderr": ("stderr", result["stderr"], not result["truncated"], "restricted")}
        manifest = build_manifest(fields, artifacts)
        store.record(manifest)
        stored = next(a for a in store.attempts(run_id) if a["attemptId"] == attempt_id)
        errors = verify_manifest(stored, {"stdout": result["stdout"], "stderr": result["stderr"]})
        attempts.append({"runnerId": path, "attemptId": attempt_id, "verdict": verdict,
                         "caseVerdicts": per, "terminationReason": result["terminationReason"],
                         "manifestErrors": errors})
    return {"preflight": pre, "attempts": attempts}
