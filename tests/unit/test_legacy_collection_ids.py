import unittest

from tools.dir06_followup_check import legacy_test_id


class LegacyCollectionIdTest(unittest.TestCase):
    def test_relocated_imported_test_case_uses_original_module_name(self):
        self.assertEqual(
            legacy_test_id("integration.test_http.HttpTest.test_read"),
            "test_http.HttpTest.test_read",
        )

    def test_unrelated_ids_are_unchanged(self):
        for test_id in ("test_http.HttpTest.test_read", "other.test_http.Case.test_read"):
            self.assertEqual(legacy_test_id(test_id), test_id)
