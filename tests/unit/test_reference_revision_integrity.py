import unittest

from reference_resolution import mark_stale, trace
from unit.test_reference_resolution import fifo_docs


class ReferenceRevisionIntegrityTest(unittest.TestCase):
    def test_source_change_invalidates_and_repeated_invalidation_is_idempotent(self):
        result = trace(fifo_docs(), "OCC-WR", max_depth=5)
        edges = result["edges"]
        self.assertTrue(edges)
        self.assertTrue(mark_stale(edges, {"DOC-FIFO": "REV-B"}))
        histories = [len(e["history"]) for e in edges]
        self.assertEqual(mark_stale(edges, {"DOC-FIFO": "REV-B"}), [])
        self.assertEqual(histories, [len(e["history"]) for e in edges])

    def test_invalid_trace_parameters(self):
        with self.assertRaises(ValueError):
            trace(fifo_docs(), "missing", max_depth=1)
        with self.assertRaises(ValueError):
            trace(fifo_docs(), "OCC-WR", max_depth=-1)
