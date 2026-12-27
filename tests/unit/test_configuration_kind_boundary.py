import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import model_loader


class ConfigurationKindBoundaryTests(unittest.TestCase):
    def test_malformed_kind_is_reported_without_hashing_it(self):
        for kind in ([], {}, 3, None):
            with self.subTest(kind=kind):
                errors = model_loader.check_configuration_records([dict(kind=kind)])
                self.assertEqual([e["rule"] for e in errors], ["unknown-kind"])
