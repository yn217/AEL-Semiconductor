"""#60 / UIA-07: on one project holding PASS, FAIL, not run, stale PASS and DEMO at once, the browser matrix and the
server's MatrixIndex must flag the same rows."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_loader
from matrix_index import MatrixIndex
from serve import display_records
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from integration.test_matrix_mixed_states_http import build, PASS_OB, NOTRUN_OB
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_offline_diagnostics_matrix import MATRIX_JS

MATRIX_MODULE = ROOT / "viewer/features/trace-graph/matrix-data.js"


def browser_flags(node, directory, records, profile):
    script = Path(directory) / "matrix-parity.mjs"
    script.write_text(MATRIX_JS, "utf8")
    data = Path(directory) / "parity-snapshot.json"
    data.write_text(json.dumps({"records": records, "profileId": profile}), "utf8")
    page = json.loads(subprocess.run([node, str(script), str(MATRIX_MODULE), str(data)], check=True,
                                     capture_output=True, encoding="utf-8", timeout=60).stdout)
    return page, {(item["req"], item["ob"]): set(item["flags"]) for item in page["items"]}


class StateParity(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        project = build(self.temp.name)
        model = model_loader.load(project)
        self.assertFalse(model.fatal)
        self.profile = model.profile
        self.records = json.loads(json.dumps(list(display_records(model))))

    def test_browser_and_server_flag_the_same_rows(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        server_page = MatrixIndex(self.records, self.profile).page(size=100)
        server = {(row["req"]["id"], row["ob"] and row["ob"]["id"]): set(row["flags"]) for row in server_page["items"]}
        browser_page, browser = browser_flags(node, self.temp.name, self.records, self.profile)
        self.assertEqual(server_page["total"], browser_page["total"])
        self.assertEqual(server, browser)
        self.assertEqual(server_page["summary"], browser_page["summary"])

    def test_not_run_beside_stale_pass_and_demo_is_unexecuted_on_both_sides(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        server = {row["ob"]["id"]: set(row["flags"]) for row in
                  MatrixIndex(self.records, self.profile).page(size=100)["items"] if row["ob"]}
        _, browser = browser_flags(node, self.temp.name, self.records, self.profile)
        browser = {ob: flags for (_, ob), flags in browser.items() if ob}
        for side, rows in (("server", server), ("browser", browser)):
            with self.subTest(side=side):
                self.assertIn("未実施", rows[NOTRUN_OB])
                self.assertIn("DEMO", rows[NOTRUN_OB])
                self.assertNotIn("未実施", rows[PASS_OB])


if __name__ == "__main__":
    unittest.main()
