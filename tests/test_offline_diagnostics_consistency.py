"""C14 (#142): same-input offline diagnostics are reproducible, and an unlinked
requirement appears consistently in the TRC-001 diagnostic and the coverage
matrix's missing-implementation/verification status.

Uses the same CLI-level pattern as test_model_cli.py: calls sael.main() in
process on a temporary copy of the sync FIFO fixture. No Playwright.
"""
import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import sael


class OfflineDiagnosticsConsistencyTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = shutil.copytree(ROOT / "examples/sync_fifo", Path(temp.name) / "fifo")
        self.side = self.root / ".sael"
        self.target = "REQ-FIFO-003-A"

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = sael.main(["--project", str(self.root), "--format", "json", *args])
        return code, json.loads(out.getvalue()), err.getvalue()

    def unlink_implementation_trace(self):
        (self.side / "traces/TR-RTL-003-A.json").unlink()

    def test_check_repeats_identically(self):
        self.unlink_implementation_trace()
        first = self.run_cli("check")
        second = self.run_cli("check")
        self.assertEqual(first[0], second[0], "exit code changed between identical runs")
        self.assertEqual(first[1]["diagnostics"], second[1]["diagnostics"],
                         "diagnostic content or order changed between identical runs")
        self.assertEqual(first[1]["summary"], second[1]["summary"])
        self.assertEqual(first[2], second[2])

    def test_unlinked_requirement_in_trc_and_coverage(self):
        self.unlink_implementation_trace()
        code, check, _ = self.run_cli("check")
        trc_for_target = [d for d in check["diagnostics"]
                          if d["ruleId"] == "TRC-001" and d["entityId"] == self.target]
        self.assertTrue(any(d["message"] == "Only candidates for implemented_by" or
                            d["message"] == "Missing implemented_by"
                            for d in trc_for_target), trc_for_target)

        code, coverage, _ = self.run_cli("coverage", "--by", "requirement")
        group = next(g for g in coverage["data"]["groups"] if g["id"] == self.target)
        self.assertEqual(group["counts"]["implementation"], 0)
        self.assertEqual(group["counts"]["passed"], 0)

        rows = [r for r in coverage["data"]["rows"] if r["requirementId"] == self.target]
        self.assertTrue(rows)
        for row in rows:
            self.assertFalse(row["implementation"], row)
            self.assertFalse(row["passed"], row)

    def test_matrix_and_trc_agree_on_baseline_fixture(self):
        code, check, _ = self.run_cli("check")
        trc_targets = {d["entityId"] for d in check["diagnostics"] if d["ruleId"] == "TRC-001"}
        _, coverage, _ = self.run_cli("coverage", "--by", "requirement")
        for group in coverage["data"]["groups"]:
            if group["id"] in trc_targets:
                self.assertLess(group["counts"]["implementation"], group["counts"]["applicable"],
                                group["id"])


if __name__ == "__main__":
    unittest.main()
