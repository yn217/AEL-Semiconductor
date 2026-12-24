import unittest

from serve import requires_trace_windows
from browse import (IMPLEMENTATION_REF_WINDOW_LIMIT, PATTERN_LINK_DEFER, TRACE_WIRE_LIMIT,
                    TRACE_WINDOW_REF_BUDGET, VERIFIED_WINDOW_LIMIT)


class PatternWindowThresholdTest(unittest.TestCase):
    def trace(self, count, owner="VP-1", state="draft", relation="observed_by"):
        return {"kind": "Trace", "relation": relation, "reviewState": state,
                "from": {"id": owner}, "anchors": [None] * count}

    def test_counts_ranges_per_pattern_across_traces(self):
        rows = [self.trace(PATTERN_LINK_DEFER), self.trace(1)]
        self.assertTrue(requires_trace_windows(rows))
        self.assertFalse(requires_trace_windows(rows[:1]))
        self.assertFalse(requires_trace_windows([rows[0], self.trace(1, owner="VP-2")]))

    def test_excludes_inactive_and_unrelated_traces(self):
        rows = [self.trace(PATTERN_LINK_DEFER + 1, state="stale"),
                self.trace(PATTERN_LINK_DEFER + 1, state="rejected"),
                self.trace(PATTERN_LINK_DEFER + 1, relation="implemented_by")]
        self.assertFalse(requires_trace_windows(rows))
        self.assertTrue(requires_trace_windows([self.trace(PATTERN_LINK_DEFER + 1,
                                                           relation="realized_by")]))

    def test_implementation_uses_its_own_window_budget(self):
        first = self.trace(IMPLEMENTATION_REF_WINDOW_LIMIT, relation="implemented_by")
        self.assertFalse(requires_trace_windows([first]))
        self.assertTrue(requires_trace_windows([first, self.trace(1, relation="implemented_by")]))
        self.assertTrue(requires_trace_windows([first, self.trace(1, owner="REQ-2",
                                                                 relation="implemented_by")]))

    def test_verification_edges_and_ranges_use_separate_budgets(self):
        edge = self.trace(0, relation="verified_by")
        self.assertFalse(requires_trace_windows([edge] * VERIFIED_WINDOW_LIMIT))
        self.assertTrue(requires_trace_windows([edge] * (VERIFIED_WINDOW_LIMIT + 1)))
        self.assertTrue(requires_trace_windows([self.trace(TRACE_WIRE_LIMIT + 1,
                                                            relation="verified_by")]))
        ranges = self.trace(TRACE_WIRE_LIMIT, relation="verified_by")
        self.assertFalse(requires_trace_windows([ranges] * (TRACE_WINDOW_REF_BUDGET // TRACE_WIRE_LIMIT)))
        self.assertTrue(requires_trace_windows([ranges] * (TRACE_WINDOW_REF_BUDGET // TRACE_WIRE_LIMIT + 1)))

    def test_eager_budget_applies_across_owners_and_relations(self):
        half = TRACE_WINDOW_REF_BUDGET // 2
        rows = [self.trace(half, owner="REQ-1", relation="implemented_by"),
                self.trace(half, owner="REQ-2", relation="implemented_by")]
        self.assertFalse(requires_trace_windows(rows))
        rows.append(self.trace(1, owner="REQ-3", relation="allocated_to"))
        self.assertTrue(requires_trace_windows(rows))


if __name__ == "__main__":
    unittest.main()
