import unittest

import eda_capability


class CapabilityIdentityTests(unittest.TestCase):
    def test_missing_identity_placeholders_are_not_experimental(self):
        for missing in (None, "", "  ", " N/A ", "NULL", "None", "-", "Unknown"):
            for name, version in ((missing, "1.0"), ("fixture-tool", missing)):
                with self.subTest(name=name, version=version):
                    result = eda_capability.classify(name, version, "sarif", "2.1.0")
                    self.assertEqual((result["status"], result["code"]), ("unsupported", "EDA-152-E01"))

    def test_real_identity_remains_experimental_and_unknown_format_rejected(self):
        result = eda_capability.classify("fixture-tool", "1.0", "sarif", "2.1.0")
        self.assertEqual(result["status"], "experimental")
        result = eda_capability.classify("fixture-tool", "1.0", "sarif", "2.0.0")
        self.assertEqual((result["status"], result["code"]), ("unsupported", "EDA-152-E02"))
