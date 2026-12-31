import unittest
from sael.combination.ordinal_boundary_probe import OrdinalBoundaryProbe, ordinal


class BoundaryTests(unittest.TestCase):
    def test_large_last_page_and_resume(self):
        probe = OrdinalBoundaryProbe([(str(i), ("0", "1")) for i in range(80)])
        start = probe.total - 2
        page = dict(total=str(probe.total), start=str(start), next=None,
                    constraintsEvaluated=False,
                    rows=[dict(selections=probe.selection(i)) for i in range(start, start+2)])
        self.assertEqual(probe.inspect(page, str(start), 2)["remaining"], "0")
        page["rows"][0]["selections"] = probe.selection(0)
        with self.assertRaises(ValueError):
            probe.inspect(page, str(start), 2)

    def test_empty_filtered_page_continues(self):
        probe = OrdinalBoundaryProbe([(str(i), ("0", "1")) for i in range(20)])
        page = dict(total=str(probe.total), start="0", next="1000", scanned=1000,
                    rows=[], constraintsEvaluated=False)
        self.assertEqual(probe.inspect(page, "0", 10, True)["remaining"], str(probe.total-1000))
        page["next"] = None
        with self.assertRaises(ValueError):
            probe.inspect(page, "0", 10, True)

    def test_reject_noncanonical_and_numeric_ordinals(self):
        for value in (1, 1.0, True, "01", "-1", "1e9", "9"*129):
            with self.assertRaises(ValueError):
                ordinal(value)

    def test_wrong_scope_and_unchecked_constraints(self):
        probe = OrdinalBoundaryProbe([("a", ("0", "1"))])
        page = dict(total="2", start="0", next=None, rows=[
            dict(selections={"a": "0"}), dict(selections={"a": "1"})],
            constraintsEvaluated=True)
        with self.assertRaises(ValueError):
            probe.inspect(page, "0", 2)

    def test_filtered_rows_must_be_unique_ordered_and_inside_scan(self):
        probe = OrdinalBoundaryProbe([("A", ("0", "1")), ("B", ("0", "1"))])
        page = dict(total="4", start="1", next="3", scanned=2, constraintsEvaluated=False,
                    rows=[dict(selections=probe.selection(i)) for i in (1, 2)])
        self.assertEqual(probe.inspect(page, "1", 2, True)["remaining"], "1")
        for positions in ((0, 1), (1, 1), (2, 1), (1, 3)):
            page["rows"] = [dict(selections=probe.selection(i)) for i in positions]
            with self.assertRaises(ValueError):
                probe.inspect(page, "1", 2, True)


if __name__ == "__main__":
    unittest.main()
