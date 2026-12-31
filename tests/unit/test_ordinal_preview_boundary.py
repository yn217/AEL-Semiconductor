import unittest
from sael.combination.ordinal_boundary_probe import OrdinalBoundaryProbe, ordinal
from decision_table import DecisionTablePreview


class LivePreviewBoundaryTests(unittest.TestCase):
    def test_actual_large_pages_and_filtered_empty(self):
        axes = [(f"A{i:02}", ("0", "1")) for i in range(80)]
        table = dict(id="DT-LARGE", profileId="default",
                     axes=[dict(id=k, partitions=[dict(id=v) for v in values])
                           for k, values in axes],
                     outputs=[dict(id="out")], rules=[])
        preview = DecisionTablePreview(table)
        probe = OrdinalBoundaryProbe(axes)
        start = 2**53 + 1
        page = preview.page(start, 3)
        result = probe.inspect(page, str(start), 3)
        self.assertEqual(result["next"], str(start+3))
        last = preview.page(probe.total-2, 5)
        self.assertEqual(probe.inspect(last, str(probe.total-2), 5)["remaining"], "0")
        empty = preview.page(start, 3, search="not-present")
        self.assertEqual(probe.inspect(empty, str(start), 3, True)["next"], str(start+1000))
        self.assertEqual(preview.page(probe.total, 1)["rows"], [])
        with self.assertRaises(ValueError):
            preview.page(probe.total + 1, 1)

    def test_reject_cursor_past_end(self):
        probe = OrdinalBoundaryProbe([("A", ("0", "1"))])
        with self.assertRaises(ValueError):
            probe.inspect({}, "3", 1)


if __name__ == "__main__":
    unittest.main()
