import importlib.util
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[2] / "tools" / "ext155_audit_preview.py"
spec = importlib.util.spec_from_file_location("ext155_audit_preview", path)
preview = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preview)


class AuditPreviewTest(unittest.TestCase):
    def test_partial_and_complete_controls(self):
        results = preview.run_fixture()
        partial = results["partial"]
        self.assertEqual((partial["knownTotal"], partial["processed"]), (52, 50))
        self.assertEqual(partial["pendingKeys"], ["K51", "K52"])
        self.assertEqual(partial["requeue"], ["K51", "K52"])
        self.assertEqual(partial["confirmedViolationKeys"], ["K03"])
        self.assertEqual((partial["completion"], partial["conformance"]),
                         ("partial", "nonconforming"))
        self.assertEqual(partial["rejected"], [("K01", "AUD-E08 duplicate_key")])
        self.assertEqual((results["complete"]["completion"], results["complete"]["conformance"]),
                         ("complete", "scoped_conformant"))


if __name__ == "__main__":
    unittest.main()
