"""Run one test module and emit machine-readable execution counts."""

from sael.project.resources import RESOURCE_ROOT
import json
import re
import sys
import unittest
from pathlib import Path


def result_exit_code(result):
    """Incomplete execution must not look like a successful evidence run."""
    if not result.wasSuccessful():
        return 1
    if (not result.testsRun or result.skipped or result.expectedFailures
            or result.unexpectedSuccesses):
        return 2
    return 0


def main():
    name = sys.argv[1]
    if Path(name).name != name or not name.startswith('test_') or not name.endswith('.py'):
        raise ValueError('Expected a test module filename')
    root = RESOURCE_ROOT
    sys.path.insert(0, str(root / 'tests'))
    selectors = sys.argv[2:]
    if selectors:
        if (len(set(selectors)) != len(selectors) or not all(
                re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*\.test_[A-Za-z_0-9]+', s) for s in selectors)):
            raise ValueError('Expected Class.test_method selectors')
        suite = unittest.defaultTestLoader.loadTestsFromNames([name[:-3] + '.' + s for s in selectors])
    else:
        suite = unittest.defaultTestLoader.discover(str(root / 'tests'), pattern=name)
    result = unittest.TextTestRunner(stream=sys.stderr, verbosity=1).run(suite)
    counts = dict(run=result.testsRun, skipped=len(result.skipped), failures=len(result.failures),
                  errors=len(result.errors), expectedFailures=len(result.expectedFailures),
                  unexpectedSuccesses=len(result.unexpectedSuccesses))
    print('SAEL_UNITTEST_RESULT=' + json.dumps(counts, sort_keys=True))
    return result_exit_code(result)


if __name__ == '__main__':
    raise SystemExit(main())
