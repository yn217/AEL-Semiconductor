"""Run one registered GUI check and write a local, revision-bound evidence manifest."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import subprocess
import uuid

ROOT = Path(__file__).resolve().parents[1]
# Commands are fixed so a study file cannot execute arbitrary commands or leak
# credentials through command arguments. Obligation mapping remains a review task.
CHECKS = {
    "workflow-navigation": ["node", "tests/workflow_navigator.mjs"],
    "source-scheduler": ["node", "tests/source_read_scheduler.mjs"],
    "comparison-workflows": ["node", "tests/gui-comparison-workflows.test.mjs"],
    "migration-browser": ["node", "tests/gui_migration_mode_browser.cjs"],
}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode().strip()


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def run_check(check, spec_revision, fixture_digest, obligations, output, timeout=90):
    if check not in CHECKS or not spec_revision or not obligations or len(set(obligations)) != len(obligations):
        raise ValueError("check, revision and unique obligations required")
    if len(fixture_digest) != 64 or any(c not in "0123456789abcdef" for c in fixture_digest):
        raise ValueError("invalid fixture digest")
    commit = git("rev-parse", "HEAD")
    clean_before = not git("status", "--porcelain", "--untracked-files=normal")
    output = Path(output).resolve()
    if output.exists():
        raise ValueError("output directory must not already exist")
    started = now()
    reason = None
    code = None
    try:
        # Test output may contain source text or secrets. Retain only the
        # process result in the evidence file.
        result = subprocess.run(CHECKS[check], cwd=ROOT, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout)
        code = result.returncode
        status = "PASS" if code == 0 else "FAIL"
        if code:
            reason = "PROCESS_EXIT_NONZERO"
    except subprocess.TimeoutExpired:
        status, reason = "TIMEOUT", "PROCESS_TIMEOUT"
    except OSError:
        status, reason = "BLOCKED", "EXECUTABLE_UNAVAILABLE"
    clean_after = not git("status", "--porcelain", "--untracked-files=normal")
    if not clean_before or not clean_after or git("rev-parse", "HEAD") != commit:
        status, reason = "BLOCKED", "WORKTREE_OR_REVISION_CHANGED_OR_DIRTY"
    finished = now()
    output.mkdir(parents=True, exist_ok=False)
    run_id = str(uuid.uuid4())
    log = json.dumps(dict(check=check, exitCode=code, result=status, reason=reason,
                          startedAt=started, finishedAt=finished), indent=2).encode()
    (output / "execution.json").write_bytes(log)
    manifest = dict(runId=run_id, commitSha=commit, specRevision=spec_revision,
                    fixtureDigest=fixture_digest, environment=sys.platform + " Python " + sys.version.split()[0],
                    browser="Chromium (Playwright)" if check == "migration-browser" else "none",
                    testVersion=sha256((ROOT / CHECKS[check][1]).read_bytes()), seed=0,
                    startedAt=started, finishedAt=finished, commands=[CHECKS[check]],
                    obligationIds=obligations, result=status, logDigest=sha256(log),
                    evidenceFiles={"logDigest": "execution.json"})
    if reason:
        manifest["failureReason"] = reason
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf8")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", required=True, choices=CHECKS)
    parser.add_argument("--spec-revision", required=True)
    parser.add_argument("--fixture", required=True, type=Path)
    parser.add_argument("--obligation", action="append", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    manifest = run_check(args.check, args.spec_revision, sha256(args.fixture.read_bytes()),
                         args.obligation, args.output)
    print(manifest["result"])
    return 0 if manifest["result"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
