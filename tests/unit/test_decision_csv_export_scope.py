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

BOM = "﻿"
SCRIPT = """
import * as m from %s
const d = JSON.parse(await new Promise(r => { let s=''; process.stdin.on('data', c => s+=c); process.stdin.on('end', () => r(s)) }))
const fetchFor = pages => async (cursor) => pages[String(cursor)]
const signal = new AbortController().signal
const out = {}
for (const mode of ['all', 'gaps']) {
  const chunks = []
  const streamed = await m.streamDecisionExport(fetchFor(d.pages[mode]), async c => { chunks.push(c) }, mode === 'gaps', signal)
  const collected = await m.collectDecisionExport(fetchFor(d.pages[mode]), mode === 'gaps', signal)
  out[mode] = {csv: chunks.join(''), streamed: {scanned: String(streamed.scanned), total: String(streamed.total), count: String(streamed.count)},
    collected: {rows: collected.rows.length, scanned: String(collected.scanned), total: String(collected.total), complete: collected.complete}}
}
out.screen = d.rows.map(r => m.decisionRowDisplay(r, d.axes))
out.csv = m.buildDecisionCsv(d.axes, d.outputs, d.rows)
process.stdout.write(JSON.stringify(out))
"""

TRICKY = [
    ("DC-1", {"a": 'say "hi"', "b": "line1\nline2"}, "defined", {"kind": "expression", "text": "x,y"}),
    ("DC-2", {"a": "=1+1", "b": "+cmd"}, "needs_review", {"kind": "expression", "text": "@SUM(A1)"}),
    ("DC-3", {"a": "plain", "b": "-5"}, "unknown", None),
]


def tricky_rows():
    rows = []
    for rid, sel, state, value in TRICKY:
        cands = [dict(value, sourceAnchorRefs=[])] if value else []
        rows.append({"id": rid, "selections": sel,
                     "cells": [{"outputId": "o", "specificationState": state, "expectationCandidates": cands}]})
    return rows


def pages_of(preview, size, gaps):
    pages, start = {}, 0
    while start is not None:
        page = preview.page(start, size, gaps_only=gaps)
        pages[str(start)] = page
        start = int(page["next"]) if page["next"] else None
    return pages


@unittest.skipUnless(shutil.which("node"), "node is required")
class DecisionCsvExportScopeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        table = fifo_table()
        preview = DecisionTablePreview(table, verified_rule_ids=[r["id"] for r in table["rules"]])
        # 7 rows per page forces the 24-row fixture across 4 pages.
        pages = {"all": pages_of(preview, 7, False), "gaps": pages_of(preview, 7, True)}
        cls.axes = [a["id"] for a in table["axes"]]
        cls.outputs = [o["id"] for o in table["outputs"]]
        for group in pages.values():
            for p in group.values():
                p.update(axes=cls.axes, outputs=cls.outputs)
        cls.fixture_pages = pages
        cls.rows = [r for p in pages["all"].values() for r in p["rows"]]
        cls.out = cls.run_node({"pages": pages, "rows": cls.rows, "axes": cls.axes, "outputs": cls.outputs})

    @staticmethod
    def run_node(payload):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "run.mjs"
            url = json.dumps((ROOT / "viewer/features/decision-table/decision-preview.mjs").as_uri())
            script.write_text(SCRIPT % url, encoding="utf8")
            done = subprocess.run(["node", str(script)], input=json.dumps(payload), capture_output=True,
                                  text=True, encoding="utf8", check=True)
        return json.loads(done.stdout)

    def test_real_preview_over_200_rows_streams_all_and_bounds_fallback(self):
        table = fifo_table()
        table["axes"].append(dict(id="scenario", partitions=[dict(id=f"s{i}") for i in range(9)]))
        preview = DecisionTablePreview(table, verified_rule_ids=[r["id"] for r in table["rules"]])
        axes = [a["id"] for a in table["axes"]]
        outputs = [o["id"] for o in table["outputs"]]
        pages = {mode: pages_of(preview, 100, mode == "gaps") for mode in ("all", "gaps")}
        for group in pages.values():
            for page in group.values():
                page.update(axes=axes, outputs=outputs)
        rows = [row for page in pages["all"].values() for row in page["rows"]]
        self.assertEqual(len(rows), 216)
        self.assertEqual(len({row["id"] for row in rows}), 216)
        result = self.run_node(dict(pages=pages, rows=rows, axes=axes, outputs=outputs))
        self.assertEqual(result["all"]["csv"], result["csv"])
        self.assertEqual(result["all"]["streamed"]["count"], "216")
        self.assertFalse(result["all"]["collected"]["complete"])
        self.assertLessEqual(result["all"]["collected"]["rows"], 200)
        self.assert_csv_matches_screen(result["csv"], result["screen"], axes, outputs)

    def test_fixture_spans_multiple_pages(self):
        self.assertGreaterEqual(len(self.fixture_pages["all"]), 2)
        self.assertEqual(len(self.rows), 24)

    def test_streamed_all_rows_covers_every_page_and_matches_single_build(self):
        a = self.out["all"]
        self.assertEqual(a["csv"], self.out["csv"])
        self.assertEqual(a["streamed"], {"scanned": "24", "total": "24", "count": "24"})
        self.assertEqual(len(list(csv.DictReader(io.StringIO(a["csv"][len(BOM):])))), 24)

    def test_gaps_only_export_follows_all_pages_and_emits_header_only_when_no_gaps(self):
        g = self.out["gaps"]
        self.assertEqual(g["streamed"], {"scanned": "24", "total": "24", "count": "0"})
        self.assertEqual(len(list(csv.reader(io.StringIO(g["csv"][len(BOM):])))), 1)

    def test_fallback_path_is_bounded_and_reports_incomplete_with_counts(self):
        # Without showSaveFilePicker the all-rows path stops after 2 pages (spec decision pending).
        c = self.out["all"]["collected"]
        self.assertFalse(c["complete"])
        self.assertEqual(c["total"], "24")
        self.assertLess(int(c["scanned"]), 24)
        self.assertLess(c["rows"], 24)

    def test_csv_matches_screen_for_fixture_rows(self):
        self.assert_csv_matches_screen(self.out["csv"], self.out["screen"], self.axes, self.outputs)

    def test_csv_matches_screen_for_quotes_newlines_and_formula_cells(self):
        rows = tricky_rows()
        out = self.run_tricky(rows)
        self.assert_csv_matches_screen(out["csv"], out["screen"], ["a", "b"], ["o"])
        records = list(csv.DictReader(io.StringIO(out["csv"][len(BOM):])))
        self.assertEqual(records[0]["a"], 'say "hi"')
        self.assertEqual(records[0]["b"], "line1\nline2")
        for rec in records:
            for value in rec.values():
                self.assertFalse(value[:1] in "=+-@\t\r" and value != "", value)

    def test_excluded_unreachable_forbidden_row_state_matches_screen(self):
        rows = [{"id": "DC-X", "selections": {"a": "1", "b": "2"}, "applicability": "excluded",
                 "reachability": "unreachable", "stimulusLegality": "forbidden",
                 "cells": [{"outputId": "o", "specificationState": "defined", "expectationCandidates": []}]}]
        out = self.run_tricky(rows)
        self.assertEqual(out["screen"][0]["rowState"], "承認済み対象外 · 到達不能 · 禁止 · 記述あり")
        self.assert_csv_matches_screen(out["csv"], out["screen"], ["a", "b"], ["o"])
        self.assertEqual(list(csv.DictReader(io.StringIO(out["csv"][len(BOM):])))[0]["hasGap"], "false")

    def run_tricky(self, rows):
        page = {"axes": ["a", "b"], "outputs": ["o"], "total": "3", "rows": rows, "next": None}
        pages = {"0": page}
        return self.run_node({"pages": {"all": pages, "gaps": pages}, "rows": rows, "axes": ["a", "b"], "outputs": ["o"]})

    def assert_csv_matches_screen(self, text, screen, axes, outputs):
        records = list(csv.DictReader(io.StringIO(text[len(BOM):])))
        self.assertEqual(len(records), len(screen))
        for rec, disp in zip(records, screen):
            self.assertEqual(rec["caseId"], disp["caseId"])
            self.assertEqual(rec["rowState"], disp["rowState"])
            for axis, shown in zip(axes, disp["axes"]):
                self.assertEqual(rec[axis].removeprefix("'") if shown[:1] in "=+-@\t\r" and shown else rec[axis], shown)
            for out, cell in zip(outputs, disp["cells"]):
                self.assertEqual(cell["outputId"], out)
                self.assertEqual(rec[out + ":state"], cell["state"])
                self.assertEqual(rec[out + ":gap"], cell["gapLabel"] or "")
                exp = rec[out + ":expectation"]
                exp = exp.removeprefix("'") if exp[:1] == "'" else exp
                self.assertEqual(exp, cell["expectation"])
                self.assertTrue(cell["text"].endswith(cell["expectation"] or "根拠なし"))


if __name__ == "__main__":
    unittest.main()
