from pathlib import Path
import unittest


class CategoryDiscoveryTest(unittest.TestCase):
    def test_root_discovery_reaches_classified_tests(self):
        root = Path(__file__).resolve().parents[1]
        for pattern in ("test_axi_write_arbiter_oracle.py", "test_security_wiring.py",
                        "test_workspace_layout_acceptance.py"):
            with self.subTest(pattern=pattern):
                loader = unittest.TestLoader()
                suite = loader.discover(str(root), pattern=pattern, top_level_dir=str(root))
                self.assertEqual(loader.errors, [])
                self.assertGreater(suite.countTestCases(), 0)
