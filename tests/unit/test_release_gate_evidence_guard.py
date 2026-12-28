import unittest
from sael.core.release_gate import reproducible_execution, evaluate


class EvidenceGuard(unittest.TestCase):
    def test_boolean_failure_cannot_be_declared_reproducible_pass(self):
        record = dict(testId="T", command="test", environment="local", expected=True, actual=False)
        self.assertFalse(reproducible_execution(record))
        self.assertTrue(reproducible_execution(dict(record, actual=True)))

    def test_malformed_records_produce_blockers(self):
        result = evaluate({}, [None, {"id": "must", "status": []}], [None], ".", [],
                          [{"id": "F", "kind": {}}])
        self.assertEqual(result["decision"], "not_ready")
        self.assertIn("INVALID_OR_DUPLICATE_ID", {b["code"] for b in result["blockers"]})
