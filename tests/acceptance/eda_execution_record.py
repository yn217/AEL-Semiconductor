"""Run the EDA acceptance suite and save its actual results (docs/93 SYS-93-04).

Usage: python tests/acceptance/eda_execution_record.py --record build/eda-acceptance.json
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
SUITE = Path(__file__).with_name("test_eda_adapter_acceptance.py")
ORACLE = ROOT / "tests/contracts/system-integration-oracles.json"


def execution_record(test_ids, outcomes):
    """An absent outcome is unexecuted and can never be interpreted as a pass."""
    digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    cases = {test_id: outcomes.get(test_id, "not-run") for test_id in test_ids}
    return dict(timestamp=datetime.now(timezone.utc).isoformat(),
                command="python tests/acceptance/eda_execution_record.py --record <path>",
                suiteSha256=digest(SUITE), oracleSha256=digest(ORACLE), cases=cases,
                passed=bool(cases) and all(status == "passed" for status in cases.values()))


class RecordedResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.outcomes = {}

    def addSuccess(self, test):
        super().addSuccess(test)
        self.outcomes[test.id()] = "passed"

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.outcomes[test.id()] = "failed"

    def addError(self, test, err):
        super().addError(test, err)
        self.outcomes[test.id()] = "error"

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.outcomes[test.id()] = "skipped"

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self.outcomes[test.id()] = "expected-failure"

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self.outcomes[test.id()] = "unexpected-success"

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            self.outcomes[test.id()] = "failed"


def test_ids(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from test_ids(item)
        else:
            yield item.id()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path, required=True)
    args = parser.parse_args()
    suite = unittest.defaultTestLoader.discover(str(SUITE.parent), pattern=SUITE.name)
    ids = list(test_ids(suite))
    result = unittest.TextTestRunner(verbosity=2, resultclass=RecordedResult).run(suite)
    record = execution_record(ids, result.outcomes)
    args.record.parent.mkdir(parents=True, exist_ok=True)
    args.record.write_text(json.dumps(record, indent=2) + "\n", encoding="utf8")
    return 0 if record["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
