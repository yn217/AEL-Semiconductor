import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from compare_technology_spikes import compare, CHECKS, DEPENDENCIES, POSITION_PROBES


def report(os_name):
    checks = [dict(name=name, passed=True) for name in CHECKS]
    by_name = {check['name']: check for check in checks}
    by_name['loopback snapshot']['status'] = by_name['restart preserves snapshot']['status'] = 200
    by_name['occupied port rejected']['exitCode'] = 1
    by_name['focused source position probes'].update(exitCode=0, skipped=False, workingDirectory='tests',
                     command=['python', '-B', '-m', 'unittest', *POSITION_PROBES],
                     output='Ran 6 tests')
    return dict(environment=dict(os=os_name, dependencies={n: dict(version='1') for n in DEPENDENCIES}),
                codeSha256='a'*64, fixtureSha256='b'*64, checks=checks, passed=True)


class CompareSpikesTest(unittest.TestCase):
    def test_matching_reports_do_not_grant_approval(self):
        result = compare(report('Windows'), report('Linux'))
        self.assertTrue(result['matched'])
        self.assertEqual(result['approval'], 'not_reviewed')

    def test_rejects_drift_and_incomplete_probes(self):
        windows, linux = report('Windows'), report('Linux')
        for change in (
            lambda r: r.update(codeSha256='c'*64),
            lambda r: r['environment']['dependencies']['pyslang'].update(version='2'),
            lambda r: r['checks'][-1].update(skipped=True),
            lambda r: r['checks'][-1].update(output='Ran 5 tests'),
            lambda r: r['checks'][2].update(exitCode=0),
            lambda r: r['checks'].append(None),
        ):
            changed = copy.deepcopy(linux)
            change(changed)
            self.assertFalse(compare(windows, changed)['matched'])
