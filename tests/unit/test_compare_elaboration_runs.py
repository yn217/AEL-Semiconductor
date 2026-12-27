import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from compare_elaboration_runs import compare, elaboration


def run_result(platform):
    leaves = [dict(path='top.u' + str(w), parent='top', module='width_leaf', definitionRef='A#width_leaf',
                   parameters={'WIDTH': str(w)}, ports=[dict(name=p, width=dict(resolved=w)) for p in ('a', 'y')])
              for w in (8, 16)]
    result = dict(status='elaborated', items=[dict(path='top')] + leaves, platform=platform,
                  parserVersion='11.0.0', executionEvidence=dict(inputDigest='input'), truncated=False)
    result['normalizedDigest'] = elaboration.normalized_digest(result)
    return result


class CompareElaborationRunsTests(unittest.TestCase):
    def test_cross_platform_width_contract_and_failures(self):
        windows, linux = run_result('Windows-10'), run_result('Linux-5')
        self.assertTrue(compare(windows, linux, True)['passed'])
        self.assertFalse(compare(windows, windows, True)['passed'])
        unsupported = dict(linux, status='unsupported')
        self.assertFalse(compare(windows, unsupported, True)['passed'])
        wrong = copy.deepcopy(linux)
        wrong['items'][2]['parameters']['WIDTH'] = '8'
        wrong['normalizedDigest'] = elaboration.normalized_digest(wrong)
        result = compare(windows, wrong, True)
        self.assertFalse(result['checks']['widthFixture'])
        self.assertFalse(result['checks']['sameResult'])
        self.assertFalse(compare(windows, dict(linux, normalizedDigest='invalid'), True)['passed'])
