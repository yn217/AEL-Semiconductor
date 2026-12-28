import unittest
from sael.analysis.sec_acceptance_audit import selector_info
from sael.analysis.sec_acceptance_audit_late import CHECKS, OPEN


class LateAuditMappingTest(unittest.TestCase):
    def test_all_requirements_have_checks_and_open_review(self):
        self.assertEqual(set(CHECKS), set(OPEN))
        self.assertEqual(set(CHECKS), {f"SEC-{n:03d}" for n in range(21, 37)})
        for requirement, checks in CHECKS.items():
            with self.subTest(requirement=requirement):
                self.assertTrue(checks)
                self.assertTrue(OPEN[requirement])
                self.assertTrue(all(selector_info(selector) for _, selector in checks))
