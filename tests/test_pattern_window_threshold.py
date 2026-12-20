import unittest

from serve import requires_pattern_windows
from browse import PATTERN_LINK_DEFER


class PatternWindowThresholdTest(unittest.TestCase):
    def trace(self, count, owner="VP-1", state="draft", relation="observed_by"):
        return {"kind": "Trace", "relation": relation, "reviewState": state,
                "from": {"id": owner}, "anchors": [None] * count}

    def test_counts_ranges_per_pattern_across_traces(self):
        rows = [self.trace(PATTERN_LINK_DEFER), self.trace(1)]
        self.assertTrue(requires_pattern_windows(rows))
        self.assertFalse(requires_pattern_windows(rows[:1]))
        self.assertFalse(requires_pattern_windows([rows[0], self.trace(1, owner="VP-2")]))

    def test_excludes_inactive_and_unrelated_traces(self):
        rows = [self.trace(PATTERN_LINK_DEFER + 1, state="stale"),
                self.trace(PATTERN_LINK_DEFER + 1, state="rejected"),
                self.trace(PATTERN_LINK_DEFER + 1, relation="implemented_by")]
        self.assertFalse(requires_pattern_windows(rows))
        self.assertTrue(requires_pattern_windows([self.trace(PATTERN_LINK_DEFER + 1,
                                                            relation="realized_by")]))


if __name__ == "__main__":
    unittest.main()
