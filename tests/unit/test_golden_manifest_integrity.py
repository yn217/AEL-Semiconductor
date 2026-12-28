import unittest

from golden_dataset import validate_manifest
from unit.test_golden_dataset import entry


class GoldenManifestIntegrityTest(unittest.TestCase):
    def test_duplicate_case_id_is_rejected_even_in_same_split(self):
        errors = validate_manifest([entry(), entry()])
        self.assertTrue(any("duplicate caseId" in error for error in errors))

    def test_string_ip_kind_is_not_a_collection(self):
        errors = validate_manifest([entry(ipKinds="FIFO")])
        self.assertTrue(any("ipKinds must" in error for error in errors))
