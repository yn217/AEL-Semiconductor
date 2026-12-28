"""Run isolated docs/98 acceptance tests and write reproducible execution evidence."""
import argparse
import hashlib
import json
import platform
import subprocess
import sys
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from acceptance.test_backup_recovery_acceptance import BackupRecoveryAcceptance


class EvidenceResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.outcomes = {}

    def addSuccess(self, test):
        super().addSuccess(test)
        self.outcomes[test._testMethodName] = "pass"

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.outcomes[test._testMethodName] = "fail"

    def addError(self, test, err):
        super().addError(test, err)
        self.outcomes[test._testMethodName] = "error"

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.outcomes[test._testMethodName] = "not_run"

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            self.outcomes[test._testMethodName] = "fail"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    oracle_path = ROOT / "tests/contracts/backup-recovery-oracles.json"
    oracles = json.loads(oracle_path.read_text(encoding="utf8"))
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(BackupRecoveryAcceptance)
    started = time.monotonic()
    result = unittest.TextTestRunner(resultclass=EvidenceResult, verbosity=1).run(suite)
    cases = {}
    for case in oracles["cases"]:
        tests = {name: result.outcomes.get(name, "not_run") for name in case["tests"]}
        cases[case["id"]] = dict(tests=tests, status="pass" if tests and all(
            value == "pass" for value in tests.values()) else "incomplete")
    system = {}
    required_system_tests = {
        "SYS-98-01": ("test_sys_98_01_missing_required_artifact",
                      "test_bkp_d02_interrupted_backup_is_invalid",
                      "test_bkp_d06_old_backup_goes_through_migration",
                      "test_bkp_d07_rebuilt_index_matches_original"),
        "SYS-98-02": ("test_sys_98_02_mixed_snapshot_or_profile_rejected",
                      "test_sys_98_02_matching_snapshot_accepted"),
        "SYS-98-03": ("test_sys_98_03_failure_is_explicit_and_canonical_protected",
                      "test_sys_98_03_unsupported_format_is_not_success",
                      "test_bkp_d03_intact_backup_activates"),
        "SYS-98-04": ("test_sys_98_04_oracle_case_is_independent_and_unexecuted_not_pass",),
    }
    for case_id, names in required_system_tests.items():
        tests = {name: result.outcomes.get(name, "not_run") for name in names}
        system[case_id] = dict(tests=tests, status="pass" if tests and all(
            value == "pass" for value in tests.values()) else "incomplete")
    try:
        revision = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                                  check=True, capture_output=True, text=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        revision = None
    inputs = ["src/sael/storage/backup_recovery.py", "src/sael/core/backup_recovery_model.py",
              "tests/acceptance/test_backup_recovery_acceptance.py", "tests/backup_recovery_fixture_adapter.py",
              "tests/contracts/backup-recovery-oracles.json", "tests/run_backup_recovery_acceptance.py"]
    evidence = dict(createdAt=datetime.now(timezone.utc).isoformat(), revision=revision,
                    python=platform.python_version(), platform=platform.system(),
                    command="python tests/run_backup_recovery_acceptance.py --output <path>",
                    seconds=round(time.monotonic() - started, 3), cases=cases, system=system,
                    inputDigests={name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in inputs})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(evidence, indent=2, sort_keys=True), encoding="utf8")
    return 0 if result.wasSuccessful() and all(
        item["status"] == "pass" for group in (cases, system) for item in group.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
