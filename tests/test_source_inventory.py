"""L11 / REM-041 / EXP-AT-02 / EXP-D02: SourceUnit inventory keeps unprocessed specification units visible."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import source_inventory as si
from api_read import View

DOC = """# 仕様

導入段落
二行目

## 機能
- 項目A
  継続行
- 項目B

|信号|意味|
|---|---|
|clk||
|rst|reset|

[^1]: 脚注本文
    脚注の続き

```sv
assign x = y;
```

~~~
# not a heading
~~~
最後の段落
""".split("\n")


class UnitSplit(unittest.TestCase):
    def kinds(self):
        return [(u["kind"], u["startLine"], u["endLine"]) for u in si.units("A", DOC)]

    def test_every_kind_is_inventoried_with_its_line_span(self):
        self.assertEqual(self.kinds(), [
            ("paragraph", 3, 4), ("list_item", 7, 8), ("list_item", 9, 9),
            ("table_header", 11, 11), ("table_header", 11, 11),
            ("table_cell", 13, 13), ("table_cell", 13, 13), ("table_cell", 14, 14), ("table_cell", 14, 14),
            ("footnote", 16, 17), ("code_block", 19, 21), ("code_block", 23, 25), ("paragraph", 26, 26)])

    def test_headings_are_context_not_units_and_a_fenced_hash_is_not_a_heading(self):
        units = si.units("A", DOC)
        self.assertNotIn("heading", {u["kind"] for u in units})
        self.assertEqual({u["parentUnitId"] for u in units[:1]}, {"A:H1"})
        self.assertEqual(units[1]["parentUnitId"], "A:H6")
        self.assertEqual(units[-1]["parentUnitId"], "A:H6")   # the '# not a heading' inside ~~~ did not start a section

    def test_an_empty_table_cell_is_explicit_not_missing(self):
        cells = [u for u in si.units("A", DOC) if u["kind"] == "table_cell"]
        empty = [(u["row"], u["column"]) for u in cells if u["empty"]]
        self.assertEqual(empty, [(1, 1)])
        self.assertEqual(len([u for u in cells if u["row"] == 1]), 2)

    def test_ids_are_unique_ordered_and_deterministic(self):
        first, again = si.units("A", DOC), si.units("A", DOC)
        self.assertEqual(first, again)
        ids = [u["id"] for u in first]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual([u["ordinal"] for u in first], list(range(1, len(first) + 1)))

    def test_an_unclosed_fence_runs_to_the_end_and_nothing_is_dropped(self):
        units = si.units("A", ["text", "```", "code", "more"])
        self.assertEqual([(u["kind"], u["startLine"], u["endLine"]) for u in units], [("paragraph", 1, 1), ("code_block", 2, 4)])

    def test_a_fence_line_with_trailing_text_does_not_close_the_block(self):
        units = si.units("A", ["```", "code", "``` info", "still code", "```", "after"])
        self.assertEqual([(u["kind"], u["startLine"], u["endLine"]) for u in units], [("code_block", 1, 5), ("paragraph", 6, 6)])

    def test_empty_and_heading_only_documents_have_no_units(self):
        self.assertEqual(si.units("A", []), [])
        self.assertEqual(si.units("A", ["# only", "", "## headings"]), [])

    def test_content_digest_changes_with_the_text(self):
        a = si.units("A", ["one"])[0]["contentDigest"]
        self.assertNotEqual(a, si.units("A", ["two"])[0]["contentDigest"])


class Disposition(unittest.TestCase):
    def test_a_unit_is_extracted_only_when_an_anchor_overlaps_its_lines(self):
        rows = si.mark(si.units("A", DOC), [("ANC-1", 8, 8), ("ANC-2", 30, 40)])
        by_line = {(r["kind"], r["startLine"]): r for r in rows}
        self.assertEqual(by_line[("list_item", 7)]["anchorRefs"], ["ANC-1"])       # overlaps the continuation line
        self.assertEqual(by_line[("list_item", 9)]["disposition"], "unprocessed")
        self.assertTrue(all(r["disposition"] == "unprocessed" for r in rows if r["startLine"] != 7))

    def test_an_anchor_touching_only_the_neighbour_does_not_cover_it(self):
        rows = si.mark(si.units("A", ["a", "", "b"]), [("ANC", 2, 2)])
        self.assertEqual([r["disposition"] for r in rows], ["unprocessed", "unprocessed"])

    def test_more_than_50_candidates_never_hide_the_unprocessed_units(self):
        lines = []
        for n in range(120):
            lines += [f"段落{n}", ""]
        spans = [(f"ANC-{n}", 2 * n + 1, 2 * n + 1) for n in range(60)]      # 60 candidates, 60 paragraphs left
        built = si.build("A", lines, spans)
        self.assertEqual(built["unitCount"], 120)
        self.assertEqual(built["unprocessed"], 60)
        self.assertFalse(built["complete"])
        self.assertEqual(len([u for u in built["units"] if u["disposition"] == "unprocessed"]), 60)

    def test_it_becomes_complete_only_when_every_unit_is_covered(self):
        lines = ["a", "", "b"]
        self.assertFalse(si.build("A", lines, [("X", 1, 1)])["complete"])
        self.assertTrue(si.build("A", lines, [("X", 1, 1), ("Y", 3, 3)])["complete"])
        self.assertFalse(si.build("A", [], [])["complete"])             # nothing inventoried is never 'complete'


class Route(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = model_loader.load(ROOT / "examples" / "sync_fifo")
        cls.view = View(cls.model)
        cls.q = {"profile": cls.model.profile, "snapshot": cls.view.snapshot}

    def get(self, **extra):
        return self.view.get("/api/v1/source-inventory", dict(self.q, **extra))

    def test_the_fixture_specification_reports_its_real_unprocessed_units(self):
        code, body = self.get(artifact="ART-SPEC", limit="500")
        self.assertEqual(code, 200, body)
        data = body["data"]
        self.assertEqual(data["unitCount"], len(data["units"]))
        self.assertGreater(data["unprocessed"], 0)
        self.assertFalse(data["complete"])
        self.assertEqual(data["unprocessed"], sum(1 for u in data["units"] if u["disposition"] == "unprocessed"))
        self.assertTrue(any(u["disposition"] == "extracted" and u["anchorRefs"] for u in data["units"]))
        self.assertEqual(data["unavailableArtifacts"], [])

    def test_paging_returns_every_unit_once(self):
        _, first = self.get(artifact="ART-SPEC", limit="50")
        seen, body = [u["id"] for u in first["data"]["units"]], first
        while body["nextCursor"]:
            _, body = self.get(artifact="ART-SPEC", limit="50", cursor=body["nextCursor"])
            seen += [u["id"] for u in body["data"]["units"]]
        self.assertEqual(len(seen), first["data"]["unitCount"])
        self.assertEqual(len(seen), len(set(seen)))

    def test_missing_unknown_and_non_specification_artifacts_are_rejected(self):
        self.assertEqual(self.get()[0], 400)
        self.assertEqual(self.get(artifact="ART-NOPE")[0], 404)
        self.assertEqual(self.get(artifact="ART-RTL")[0], 422)

    def test_a_snapshot_mismatch_is_a_retryable_conflict(self):
        code, body = self.view.get("/api/v1/source-inventory", {"profile": self.model.profile, "snapshot": "0" * 64, "artifact": "ART-SPEC"})
        self.assertEqual(code, 409)
        self.assertTrue(body["retryable"])


if __name__ == "__main__":
    unittest.main()
