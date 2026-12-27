"""DIR-08: old->new path map and regression runner behave and refuse to fake results."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))
import dir08_path_map as pm
import regression_suite as rs


class PathMapTest(unittest.TestCase):
    def test_every_ledger_file_resolves(self):
        self.assertEqual(pm.check(), [])

    def test_known_moves_per_phase(self):
        m = pm.move_map()
        self.assertEqual(m["sael.py"][0], "src/sael/cli/main.py")
        self.assertEqual(m["tests/async_fifo_oracle.py"][0], "tests/reference/async_fifo_oracle.py")
        sources = {v[1] for v in m.values()}
        self.assertEqual(sources, {"DIR-02", "DIR-03", "DIR-04", "DIR-05", "DIR-06"})
        self.assertEqual(m["docs/01-product-requirements.md"][0], "specifications/product/01-product-requirements.md")

    def test_unmoved_path_is_identity(self):
        self.assertEqual(pm.current_path("README.md"), "README.md")

    def test_detects_missing_file(self):
        led = json.loads((ROOT / "inventory/dir-migration-ledger.json").read_text(encoding="utf-8"))
        led["entries"][0]["old_path"] = "no/such/file.txt"
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "l.json"
            p.write_text(json.dumps(led), encoding="utf-8")
            errs = pm.check(str(p))
        self.assertTrue(any("no/such/file.txt" in e for e in errs))


class RegressionSuiteTest(unittest.TestCase):
    def test_missing_prerequisite_is_not_run_not_pass(self):
        r = rs.run_stage("x", "k", [sys.executable, "-c", "pass"], lambda: "missing tool", 10)
        self.assertEqual(r["status"], "not-run")
        self.assertEqual(r["reason"], "missing tool")

    def test_failing_command_is_fail(self):
        r = rs.run_stage("x", "k", [sys.executable, "-c", "import sys; sys.exit(3)"], None, 10)
        self.assertEqual((r["status"], r["returncode"]), ("fail", 3))

    def test_passing_command_is_pass(self):
        r = rs.run_stage("x", "k", [sys.executable, "-c", "pass"], None, 10)
        self.assertEqual(r["status"], "pass")

    def test_timeout_is_fail(self):
        r = rs.run_stage("x", "k", [sys.executable, "-c", "import time; time.sleep(5)"], None, 1)
        self.assertEqual(r["status"], "fail")

    def test_stage_set_covers_required_areas(self):
        kinds = {s[1] for s in rs.STAGES}
        for k in ("link", "import", "startup", "cli", "api", "mcp", "browser", "rtl", "contract-runner", "ledger"):
            self.assertIn(k, kinds)
        ids = [s[0] for s in rs.STAGES]
        self.assertEqual(len(ids), len(set(ids)))

    def test_unknown_stage_rejected_and_strict_flags_not_run(self):
        self.assertEqual(rs.main(["--stage", "nope"]), 2)
        orig = rs.STAGES
        rs.STAGES = [("a", "k", [sys.executable, "-c", "pass"], lambda: "n/a")]
        try:
            self.assertEqual(rs.main([]), 0)
            self.assertEqual(rs.main(["--strict"]), 1)
        finally:
            rs.STAGES = orig


if __name__ == "__main__":
    unittest.main()
