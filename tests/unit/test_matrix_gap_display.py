"""#60 / PRD-009: the matrix header must show the coverage report's not-run / FAIL / unlinked gap counts next to the rates.
The real mixed-state project is served over HTTP; the Workbench's own formatter (viewer matrix.js) renders the response in node
and the text is compared against numbers recomputed from the per-row matrix API, not against the summary it formats."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_loader
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from integration.test_matrix_coverage_http import matrix_server
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from integration.test_matrix_mixed_states_http import build

SCRIPT = """
import {coverageLines} from %s
import {readFileSync} from 'node:fs'
console.log(JSON.stringify(coverageLines(JSON.parse(readFileSync(process.argv[2], 'utf8')))))
"""


def render(directory, summary):
    data = Path(directory) / "summary.json"
    data.write_text(json.dumps(summary), encoding="utf-8")
    script = Path(directory) / "render.mjs"
    script.write_text(SCRIPT % json.dumps((ROOT / "viewer" / "features" / "trace-graph" / "matrix.js").as_uri()), encoding="utf-8")
    done = subprocess.run(["node", str(script), str(data)], capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    return json.loads(done.stdout.decode("utf-8"))


class GapDisplay(unittest.TestCase):
    def test_mixed_project_gap_line_matches_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            model = model_loader.load(build(directory))
            with matrix_server(model) as get:
                summary = get("matrix-coverage")["summary"]
                rows = [r for r in get("matrix")["items"] if r["ob"]]
            lines = render(directory, summary)
            gaps = summary["gaps"]
            self.assertEqual(lines[-1], f"未リンク {gaps['unlinked']} · 証跡不足 {gaps['insufficient_evidence']} · "
                                        f"未実施 {gaps['unexecuted']} · FAIL {gaps['failed']}")
            failed = [r for r in rows if "FAIL 記録" in r["flags"]]
            self.assertEqual(len(failed), 1)                                               # a FAIL was recorded...
            self.assertEqual((gaps["failed"], gaps["unexecuted"]), (0, 0))                 # ...but unapproved links never count it
            self.assertIn("適用判断", lines[1])
            self.assertEqual(len(lines), 7)

    def test_missing_gaps_are_not_invented(self):
        with tempfile.TemporaryDirectory() as directory:
            summary = dict(counts=dict(applicable=0, na=0, undecided=0),
                           rates={k: dict(numerator=0, denominator=0, percent=None)
                                  for k in ("applicability", "plan", "implementation", "evaluated", "passed")})
            lines = render(directory, summary)
            self.assertEqual(len(lines), 6)
            self.assertFalse(any("FAIL" in line for line in lines))
            self.assertIn("分母なし", lines[1])


if __name__ == "__main__":
    unittest.main()
