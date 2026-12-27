import unittest
from sael.analysis.engineering_preview import evaluate_preview


class EngineeringPreviewTest(unittest.TestCase):
    def test_scope_and_direct_binding(self):
        record = dict(snapshotId="S", profileId="P", input=dict(
            binding=dict(snapshot="S", profile="P", producerRef="A", consumerRef="B"), endpoints=[]))
        result = evaluate_preview("ip_integration", record, "S", "P")
        self.assertEqual(result["result"]["status"], "unknown")
        self.assertFalse(result["result"]["integrationVerified"])
        with self.assertRaises(ValueError):
            evaluate_preview("ip_integration", record, "other", "P")
        with self.assertRaises(ValueError):
            evaluate_preview("execute", record, "S", "P")
