import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from sael.analysis.interpretation_compare_view import compare_input, main, render_report


def record(id_, anchor, **kwargs):
    value = dict(id=id_, targetKey="T1", attemptRef="A", scopeDigest="S", classification="defined_direct",
                 observableRefs=["wr_accept"], phase="sampled", conditionRef="full", expected=["reject"],
                 sourceAnchorRefs=[anchor])
    value.update(kwargs)
    return value


class InterpretationViewTest(unittest.TestCase):
    def data(self):
        return dict(plan=dict(scopeDigest="S", targetKeys=["T1", "T2"]),
                    leftRecords=[record("L", "shared")], rightRecords=[record("R", "other", expected=["accept"])])

    def test_report_separates_lanes_evidence_and_unprocessed(self):
        result = compare_input(self.data())
        self.assertEqual(result["diffs"][0]["relation"], "expectation_difference")
        self.assertEqual(result["diffs"][0]["evidenceComparison"],
                         dict(common=[], leftOnly=["shared"], rightOnly=["other"]))
        report = render_report(result)
        for text in ("Left records and sources", "Right records and sources", "shared", "other", "T2", "unprocessed"):
            self.assertIn(text, report)
        self.assertFalse(result["approved"])

    def test_bad_and_duplicate_records_are_rejected_without_cross_lane_fill(self):
        data = self.data()
        data["rightRecords"] = [record("R", "x"), record("R", "y"), record("X", "x", observableRefs="bad")]
        result = compare_input(data)
        self.assertEqual(result["diffs"][0]["relation"], "one_sided_finding")
        self.assertEqual(len(result["rejected"]["right"]), 3)
        self.assertEqual(result["matrix"]["T1"]["right"], "unprocessed")

    def test_report_escapes_input_and_cli_does_not_modify_file(self):
        data = self.data()
        data["leftRecords"][0]["sourceAnchorRefs"] = ["<script>|`x`"]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "input.json"
            path.write_text(json.dumps(data), encoding="utf8")
            before = path.read_bytes()
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                self.assertEqual(main([str(path)]), 0)
            self.assertNotIn("<script>", stdout.getvalue())
            self.assertIn("&#124;", stdout.getvalue())
            self.assertEqual(path.read_bytes(), before)
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                self.assertEqual(main([str(path), "--format", "json"]), 0)
            self.assertFalse(json.loads(stdout.getvalue())["approved"])

    def test_invalid_plan_and_missing_file_fail(self):
        data = self.data()
        data["plan"]["targetKeys"] = ["T1", "T1"]
        with self.assertRaises(ValueError):
            compare_input(data)
        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main([str(Path(temp) / "missing.json")]), 2)


if __name__ == "__main__":
    unittest.main()
