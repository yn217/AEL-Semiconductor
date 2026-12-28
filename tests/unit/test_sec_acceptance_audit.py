import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from sael.analysis import sec_acceptance_audit as audit


class SecAcceptanceAuditTests(unittest.TestCase):
    def test_all_mapped_checks_exist_and_keep_open_review(self):
        self.assertEqual(set(audit.CHECKS), set(audit.OPEN))
        for key, checks in audit.CHECKS.items():
            self.assertTrue(audit.OPEN[key])
            for _, selector in checks:
                self.assertTrue(audit.selector_info(selector), (key, selector))
        self.assertFalse(audit.selector_info('../test_x:X.test_one'))

    def test_static_reference_never_promotes_acceptance(self):
        with patch.object(audit, 'fingerprint', return_value='same'), \
             patch.object(audit.subprocess, 'run') as run:
            report = audit.audit('SEC-012')
        run.assert_not_called()
        row = report['requirements']['SEC-012']
        self.assertEqual(row['acceptance'], 'unverified')
        self.assertTrue(all(c['evidenceState'] == 'not_run' for c in row['checks']))

    def test_changed_source_invalidates_even_successful_checks(self):
        checks = {'SEC-X': [('check', 'test_x:X.test_one')]}
        result = {'test_x:X.test_one': dict(state='passed', run=1, failures=0, errors=0, skipped=0,
                                           expectedFailures=0, unexpectedSuccesses=0)}
        proc = SimpleNamespace(returncode=0, stdout=json.dumps(result))
        with patch.object(audit, 'fingerprint', side_effect=['old', 'new']), \
             patch.object(audit, 'selector_info', return_value=True), \
             patch.object(audit.subprocess, 'run', return_value=proc):
            report = audit.run_audit(checks, {'SEC-X': 'manual review'}, 'SEC-X', True)
        row = report['requirements']['SEC-X']
        self.assertEqual(row['checks'][0]['evidenceState'], 'stale')
        self.assertEqual(row['acceptance'], 'unverified')
        self.assertFalse(report['sourceUnchanged'])

    def test_skipped_or_malformed_success_is_not_passed(self):
        checks = {'SEC-X': [('check', 'test_x:X.test_one')]}
        result = {'test_x:X.test_one': dict(state='passed', run=1, skipped=1)}
        proc = SimpleNamespace(returncode=0, stdout=json.dumps(result))
        with patch.object(audit, 'fingerprint', return_value='same'), \
             patch.object(audit, 'selector_info', return_value=True), \
             patch.object(audit.subprocess, 'run', return_value=proc):
            report = audit.run_audit(checks, {'SEC-X': 'manual review'}, 'SEC-X', True)
        self.assertEqual(report['requirements']['SEC-X']['checks'][0]['evidenceState'], 'invalid_evidence')

    def test_execution_requires_one_selected_requirement(self):
        with self.assertRaises(ValueError):
            audit.audit(execute=True)

    def test_recorded_evidence_requires_matching_fingerprints(self):
        result = dict(state='passed', run=1, failures=0, errors=0, skipped=0,
                      expectedFailures=0, unexpectedSuccesses=0)
        report = dict(sourceUnchanged=True, sourceFingerprint='a', finalSourceFingerprint='a',
                      command=['python'], requirements={'SEC-X': dict(checks=[dict(evidenceState='passed', result=result)])})
        self.assertEqual(audit.recorded_state(report, 'a'), 'current_focused')
        self.assertEqual(audit.recorded_state(report, 'b'), 'stale')
        result['skipped'] = 1
        self.assertEqual(audit.recorded_state(report, 'a'), 'invalid')
