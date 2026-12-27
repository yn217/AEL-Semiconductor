import sys
import unittest
from itertools import product
from math import prod
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from decision_table import DecisionTablePreview


def defined_rule():
    value = dict(kind="literal", value=dict(type="integer", value="1"), sourceAnchorRefs=["ANC-SPEC"])
    return dict(id="ALL", selector={}, expectations={"out": value}, priority=None, priorityAnchorRefs=[])


def table(radices, rules=()):
    axes = [dict(id=f"a{i:02}", partitions=[dict(id=f"p{j:04}") for j in range(r)])
            for i, r in enumerate(radices)]
    return dict(id="DT-BIG", profileId="default", axes=axes, outputs=[dict(id="out")], rules=list(rules))


def oracle_selection(radices, ordinal):
    digits = []
    for r in reversed(radices):
        ordinal, d = divmod(ordinal, r)
        digits.append(d)
    return {f"a{i:02}": f"p{d:04}" for i, d in enumerate(reversed(digits))}


class DecisionTableScaleTest(unittest.TestCase):
    def test_exact_total_beyond_float_and_js_safe_integer(self):
        for radices in ([3] * 40, [100] * 20, [7919] * 30):
            preview = DecisionTablePreview(table(radices))
            expected = prod(radices)
            self.assertEqual(preview.total, expected)
            page = preview.page(size=1)
            self.assertEqual(page["total"], str(expected))
            self.assertEqual(page["next"], "1")
        self.assertGreater(prod([3] * 40), 2 ** 53)

    def test_pages_near_end_and_exact_resume_cursor(self):
        radices = [97] * 30
        preview = DecisionTablePreview(table(radices))
        total = prod(radices)
        for start in (0, 2 ** 53 - 1, 2 ** 53, 2 ** 64 + 5, total // 3, total - 7, total - 1):
            page = preview.page(start=start, size=5)
            self.assertEqual(page["start"], str(start))
            for offset, row in enumerate(page["rows"]):
                self.assertEqual(row["selections"], oracle_selection(radices, start + offset))
            self.assertEqual(len(page["rows"]), min(5, total - start))
            if start + 5 < total:
                self.assertEqual(page["next"], str(start + 5))
            else:
                self.assertIsNone(page["next"])

    def test_start_at_or_after_total_returns_no_rows_and_no_cursor(self):
        preview = DecisionTablePreview(table([97] * 30))
        total = preview.total
        for start in (total, total + 1, total * 10):
            page = preview.page(start=start, size=3)
            self.assertEqual((page["rows"], page["next"], page["total"]), ([], None, str(total)))

    def test_consecutive_pages_are_disjoint_and_contiguous(self):
        radices = [1000003] * 20
        preview = DecisionTablePreview(table(radices))
        cursor = prod(radices) - 12
        seen = []
        while cursor is not None:
            page = preview.page(start=cursor, size=5)
            seen += [r["id"] for r in page["rows"]]
            cursor = int(page["next"]) if page["next"] else None
        self.assertEqual(len(seen), 12)
        self.assertEqual(len(set(seen)), 12)

    def test_ordinal_limit_boundary(self):
        DecisionTablePreview(table([10] * 127))
        with self.assertRaises(ValueError):
            DecisionTablePreview(table([10] * 128))
        with self.assertRaises(ValueError):
            DecisionTablePreview(table([10] * 127 + [11]))

    def test_filter_total_is_exact_and_gap_scan_reports_unevaluated_remainder(self):
        radices = [97] * 30
        preview = DecisionTablePreview(table(radices, [defined_rule()]), verified_rule_ids=["ALL"])
        page = preview.page(size=2, filters={"a00": "p0001"})
        self.assertEqual(page["total"], str(prod(radices[1:])))
        self.assertTrue(all(r["selections"]["a00"] == "p0001" for r in page["rows"]))
        scan = preview.page(size=5, gaps_only=True)
        self.assertEqual(scan["rows"], [])
        self.assertEqual((scan["scanned"], scan["next"]), (1000, "1000"))
        self.assertEqual(scan["total"], str(prod(radices)))

    def test_bounded_scan_reports_end_only_at_total(self):
        preview = DecisionTablePreview(table([3, 3], [defined_rule()]), verified_rule_ids=["ALL"])
        scan = preview.page(start=0, size=5, gaps_only=True)
        self.assertEqual((scan["scanned"], scan["next"]), (9, None))

    def test_invalid_cursor_types_rejected(self):
        preview = DecisionTablePreview(table([3, 3]))
        for start in (-1, 1.0, "1", True, None):
            with self.assertRaises(ValueError):
                preview.page(start=start)

    def test_small_table_matches_full_enumeration(self):
        radices = [2, 3, 4]
        preview = DecisionTablePreview(table(radices))
        rows = []
        cursor = 0
        while cursor is not None:
            page = preview.page(start=cursor, size=7)
            rows += [r["selections"] for r in page["rows"]]
            cursor = int(page["next"]) if page["next"] else None
        expected = [dict(zip((f"a{i:02}" for i in range(3)), (f"p{d:04}" for d in combo)))
                    for combo in product(*(range(r) for r in radices))]
        self.assertEqual(rows, expected)


if __name__ == "__main__":
    unittest.main()
