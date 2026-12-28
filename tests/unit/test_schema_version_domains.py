import unittest

from sael.core.schema_version_domains import VERSION_DOMAINS, step_description, validate_versions, version_changes


class VersionDomainTests(unittest.TestCase):
    def test_separate_domains_and_no_semver_conversion(self):
        source = dict.fromkeys(VERSION_DOMAINS, 1)
        target = dict(source, indexFormatVersion=2)
        result = version_changes(source, target)
        self.assertTrue(result["rebuildIndex"])
        self.assertFalse(result["migrateCanonical"])
        self.assertEqual(result["compatibility"], "unknown")
        self.assertTrue(version_changes(source, dict(source, recordSchemaVersion=2))["migrateCanonical"])

    def test_invalid_and_downgrade(self):
        source = dict.fromkeys(VERSION_DOMAINS, 2)
        self.assertTrue(validate_versions(dict(source, recordSchemaVersion="2.0")))
        self.assertTrue(validate_versions(dict(source, apiMajor=True)))
        self.assertTrue(validate_versions(dict(source, extra=1)))
        self.assertEqual(version_changes(source, dict(source, apiMajor=1))["status"], "unsupported_downgrade")

    def test_step_requires_invariants(self):
        step = step_description("S", "1", "Requirement", ["id exists"], ["id preserved"], "unknown")
        self.assertEqual(step["reversible"], "unknown")
        with self.assertRaises(ValueError):
            step_description("S", "1", "Requirement", [], ["id preserved"], True)
