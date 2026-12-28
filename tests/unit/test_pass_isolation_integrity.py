import unittest

from analysis_pass import IsolationError, build_package, check_access, verify_package


class PassIsolationIntegrityTest(unittest.TestCase):
    def test_path_traversal_cannot_bypass_prior_output_boundary(self):
        self.assertEqual(check_access(["w/in/../out/result.json"], ["w/out"]), ["w/in/../out/result.json"])
        self.assertEqual(check_access(["w/outside/result.json"], ["w/out"]), [])

    def test_package_mutation_and_nested_secrets_are_rejected(self):
        with self.assertRaises(IsolationError):
            build_package([dict(kind="source", metadata=dict(api_key="secret"))])
        package = build_package([dict(kind="source", text="original")])
        package["items"][0]["text"] = "modified"
        with self.assertRaises(IsolationError):
            verify_package(package)
