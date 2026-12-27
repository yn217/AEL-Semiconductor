"""Cross-check fixed vectors against the written FIFO table without RTL or product evaluators.

This mechanical check does not replace independent human review.
"""
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "examples/sync_fifo/specs/fifo.md"


def specification_rows():
    text = SPEC.read_text(encoding="utf-8")
    section = text.split("### REQ-FIFO-007 ", 1)[1].split("<!--", 1)[0]
    rows = {}
    for line in section.splitlines():
        if not line.startswith("|"):
            continue
        fields = line.strip().strip("|").split("|")
        if len(fields) != 6 or fields[0] in ("pre occupancy", "---"):
            continue
        occupancy, wr, rd, wa, ra, post = fields
        levels = {"0": 0, "1..DEPTH-1": 4, "DEPTH": 8}
        if occupancy not in levels:
            raise AssertionError("Unrecognized specification row: " + line)
        pre = levels[occupancy]
        post_values = {"0": 0, "1": 1, "unchanged": pre, "pre-1": pre - 1,
                       "pre+1": pre + 1, "DEPTH": 8, "DEPTH-1": 7}
        key = (1, pre, int(wr), int(rd))
        if key in rows:
            raise AssertionError("Duplicate specification row")
        rows[key] = dict(wr_accept=int(wa), rd_accept=int(ra),
                         post_occupancy=post_values[post], post_rd_valid=int(ra))
    if len(rows) != 12:
        raise AssertionError("Expected twelve reset-released specification rows")
    # REQ-FIFO-005 resets state and suppresses both accepts at each reset edge.
    for pre in (0, 4, 8):
        for wr in (0, 1):
            for rd in (0, 1):
                rows[(0, pre, wr, rd)] = dict(wr_accept=0, rd_accept=0, post_occupancy=0, post_rd_valid=0)
    return rows


class FifoSpecificationTableTest(unittest.TestCase):
    def test_fixed_vectors_match_specification(self):
        expected = specification_rows()
        for path in ("tests/contracts/fifo-decision-oracle.json", "tests/fixtures/fifo-decision-reference.json"):
            with self.subTest(path=path):
                document = json.loads((ROOT / path).read_text(encoding="utf-8"))
                actual = {}
                for row in document["rows"]:
                    i = row["input"]
                    key = tuple(i[k] for k in ("rst_n", "pre_occupancy", "wr_en", "rd_en"))
                    self.assertNotIn(key, actual)
                    actual[key] = row["expected"]
                self.assertEqual(actual, expected)


if __name__ == "__main__":
    unittest.main()
