import csv
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from decision_table import DecisionTablePreview
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_decision_table import fifo_table

OCC = {"empty": 0, "middle": 4, "full": 8}
OUTPUTS = ("wr_accept", "rd_accept", "post_occupancy", "post_rd_valid")
BOM = "﻿"
SCRIPT = """
import {buildDecisionCsv} from %s
const d = JSON.parse(await new Promise(r => { let s=''; process.stdin.on('data', c => s+=c); process.stdin.on('end', () => r(s)) }))
process.stdout.write(buildDecisionCsv(d.axes, d.outputs, d.rows))
"""


@unittest.skipUnless(shutil.which("node"), "node is required")
class DecisionCsvOracleTest(unittest.TestCase):
    def test_all_24_rows_exported_as_csv_match_fixed_oracle(self):
        table = fifo_table()
        preview = DecisionTablePreview(table, verified_rule_ids=[r["id"] for r in table["rules"]])
        rows, start = [], 0
        while start is not None:
            page = preview.page(start, 7)
            rows += page["rows"]
            start = int(page["next"]) if page["next"] else None
        axes = [a["id"] for a in table["axes"]]
        payload = json.dumps(dict(axes=axes, outputs=list(OUTPUTS), rows=rows))
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "run.mjs"
            url = json.dumps((ROOT / "viewer/features/decision-table/decision-preview.mjs").as_uri())
            script.write_text(SCRIPT % url, encoding="utf8")
            done = subprocess.run(["node", str(script)], input=payload, capture_output=True,
                                  text=True, encoding="utf8", check=True)
        text = done.stdout
        self.assertTrue(text.startswith(BOM))
        records = list(csv.DictReader(io.StringIO(text[len(BOM):])))
        oracle = json.loads((ROOT / "tests/contracts/fifo-decision-oracle.json").read_text(encoding="utf8"))
        self.assertEqual(len(records), 24)
        self.assertEqual(len(oracle["rows"]), 24)
        self.assertEqual(len({r["caseId"] for r in records}), 24)
        actual = {}
        for rec in records:
            key = (int(rec["rst"]), OCC[rec["occ"]], int(rec["wr"]), int(rec["rd"]))
            for out in OUTPUTS:
                self.assertEqual(rec[out + ":state"], "defined")
            self.assertEqual(rec["hasGap"], "false")
            actual[key] = {o: int(rec[o + ":expectation"].removeprefix("integer: ")) for o in OUTPUTS}
        for ref in oracle["rows"]:
            i = ref["input"]
            self.assertEqual(actual[(i["rst_n"], i["pre_occupancy"], i["wr_en"], i["rd_en"])], ref["expected"], ref["id"])


if __name__ == "__main__":
    unittest.main()
