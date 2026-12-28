import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import formal_workbench as wb


class FormalAuditRetryTests(unittest.TestCase):
    def test_timeout_is_not_cached_and_contradiction_is_explained(self):
        a = dict(op='var', name='a')
        scope = dict(coverageScopeId='scope', snapshotId='s', profileId='p', generation=1, documents=[])
        spec = dict(types={'a': {'kind': 'bool'}}, evidence=[{}], approximation='UNKNOWN',
                    assumptions=[dict(id='A', origin='EXPLICIT', evidenceRefs=['e'], expression=a),
                                 dict(id='B', origin='ASSUMPTION', evidenceRefs=['e'], expression=dict(op='not', args=[a]))],
                    obligations=[dict(id='F', kind='SAT', origin='EXPLICIT', evidenceRefs=['e'], terms=dict(condition=a))])
        with tempfile.TemporaryDirectory() as root, patch.object(wb, 'bound_evidence', return_value={'e': {}}):
            Path(root, '.sael', 'coverage').mkdir(parents=True)
            token = wb.action(root, scope, 'formal-preview', 'author', 'review', spec)['previewDigest']
            dg = wb.action(root, scope, 'formal-save', 'author', 'review', dict(spec=spec, previewDigest=token))['modelDigest']
            audit = lambda: wb.action(root, scope, 'formal-assumption-audit', 'reviewer', 'audit', dict(modelDigest=dg))
            with patch.object(wb, 'solve', return_value=dict(result='TIMEOUT', assumptionStatus='unknown')):
                self.assertFalse(audit()['reused'])
            report = audit()
            self.assertFalse(report['reused'])
            self.assertEqual((report['result'], report['solverResult'], report['assumptionStatus']),
                             ('UNSAT', 'BLOCKED', 'inconsistent'))
            self.assertEqual(set(report['core']), {'A', 'B'})
            self.assertTrue(audit()['reused'])


if __name__ == '__main__':
    unittest.main()
