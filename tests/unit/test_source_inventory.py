"""L11 / REM-041 / EXP-AT-02 / EXP-D02: SourceUnit inventory keeps unprocessed specification units visible."""
import json
import copy
import hashlib
import tempfile
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import source_inventory as si
from source_index import Source, version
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


def span(first, last, c0=1, c1=None, lines=DOC):
    return dict(startLine=first, startColumn=c0, endLine=last, endColumn=c1 if c1 is not None else len(lines[last - 1]) + 1)


class UnitSplit(unittest.TestCase):
    def test_unanalysed_image_stays_open_even_when_anchored(self):
        plain = ['# 仕様', '', '本文']
        inventory = si.build('A', plain, [('R1', span(1, 1, lines=plain)), ('R2', span(3, 3, lines=plain))])
        self.assertTrue(inventory['complete'])
        self.assertEqual(inventory['unprocessed'], 0)

        picture = ['# 仕様', '', '![波形](wave.png)']
        inventory = si.build('A', picture, [('R1', span(1, 1, lines=picture)), ('R2', span(3, 3, lines=picture))])
        image = [u for u in inventory['units'] if u['kind'] == 'paragraph'][0]
        self.assertEqual(image['disposition'], 'extracted')
        self.assertEqual(image['diagnostics'], ['image_unanalysed'])
        self.assertFalse(inventory['complete'])
        self.assertEqual(inventory['unprocessed'], 1)

        paged = si.build_paged('A', picture, [('R1', span(1, 1, lines=picture)), ('R2', span(3, 3, lines=picture))])
        try:
            self.assertFalse(paged['complete'])
            self.assertEqual(paged['unprocessed'], 1)
        finally:
            paged['pages'].close()

    def test_oversized_line_is_hashed_and_remains_unprocessed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'spec.md'
            long_line = '😀' * 270000
            path.write_bytes(('# Before\r\n\r\n' + long_line + '\r\n\r\nAfter\r\n').encode())
            source = Source(path, version(path.stat()))
            inventory = si.build_paged('A', si.IndexedLines(source), [
                ('R', dict(startLine=1, startColumn=1, endLine=5, endColumn=999999))])
            try:
                rows, count = inventory['pages'].page(0, 10)
                self.assertEqual(count, 3)
                self.assertEqual([r['disposition'] for r in rows], ['extracted', 'unprocessed', 'unprocessed'])
                self.assertEqual(rows[1]['contentDigest'], hashlib.sha256(long_line.encode()).hexdigest())
                self.assertEqual(rows[1]['endColumn'], len(long_line) + 1)
                self.assertTrue(rows[1]['opaque'])
                self.assertFalse(inventory['complete'])
            finally:
                inventory['pages'].close()

    def test_oversized_line_inside_fence_preserves_full_digest(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'spec.md'
            block = '```sv\n' + 'x' * (1024 * 1024 + 1) + '\n```'
            path.write_text(block + '\n\nAfter\n', encoding='utf8')
            source = Source(path, version(path.stat()))
            rows = si.units('A', si.IndexedLines(source))
            self.assertEqual([r['kind'] for r in rows], ['code_block', 'paragraph'])
            self.assertEqual(rows[0]['contentDigest'], hashlib.sha256(block.encode()).hexdigest())
            self.assertTrue(all(r['opaque'] for r in rows))
            self.assertTrue(all(r['disposition'] == 'unprocessed' for r in si.mark(rows, [])))

    def test_multiline_units_hash_without_slicing_the_source(self):
        class Lines:
            def __init__(self, rows):
                self.rows = rows

            def __len__(self):
                return len(self.rows)

            def __getitem__(self, index):
                if isinstance(index, slice):
                    raise AssertionError('Source slices materialize entire units')
                return self.rows[index]

        cases = [('paragraph', ['仕様😀'] * 20000),
                 ('code_block', ['```sv', *(['assign x = y;'] * 20000), '```']),
                 ('list_item', ['- 項目', '  続き']),
                 ('footnote', ['[^1]: 注記', '    続き'])]
        for kind, lines in cases:
            with self.subTest(kind=kind):
                unit, = si.units('A', Lines(lines))
                content = '\n'.join(lines).encode('utf8')
                identity = hashlib.sha256(kind.encode() + b'\0' + content).hexdigest()[:12]
                self.assertEqual(unit['kind'], kind)
                self.assertEqual(unit['id'], f'A:{identity}-1')
                self.assertEqual(unit['contentDigest'], hashlib.sha256(content).hexdigest())

    def test_code_runs_and_unmatched_ticks_preserve_cell_spans(self):
        row = '| 😀 ``a`|b`` | `unclosed | 最後 |'
        cells = si._cells(row)
        self.assertEqual([c[0] for c in cells], ['😀 ``a`|b``', '`unclosed', '最後'])
        for value, start, end in cells:
            self.assertEqual(row[start - 1:end - 1], value)
        self.assertEqual([c[0] for c in si._cells(r'| a\|b | c |')], [r'a\|b', 'c'])

    def kinds(self, lines=DOC):
        return [(u["kind"], u["startLine"], u["endLine"]) for u in si.units("A", lines)]

    def test_every_kind_is_inventoried_with_its_line_span(self):
        self.assertEqual(self.kinds(), [
            ("heading", 1, 1), ("paragraph", 3, 4), ("heading", 6, 6), ("list_item", 7, 8), ("list_item", 9, 9),
            ("table_header", 11, 11), ("table_header", 11, 11),
            ("table_cell", 13, 13), ("table_cell", 13, 13), ("table_cell", 14, 14), ("table_cell", 14, 14),
            ("footnote", 16, 17), ("code_block", 19, 21), ("code_block", 23, 25), ("paragraph", 26, 26)])

    def test_headings_are_units_and_children_hang_under_the_nearest_shallower_one(self):
        units = si.units("A", DOC)
        by = {(u["kind"], u["startLine"]): u for u in units}
        self.assertIsNone(by[("heading", 1)]["parentUnitId"])
        self.assertEqual(by[("paragraph", 3)]["parentUnitId"], by[("heading", 1)]["id"])
        self.assertEqual(by[("heading", 6)]["parentUnitId"], by[("heading", 1)]["id"])
        self.assertEqual(by[("list_item", 7)]["parentUnitId"], by[("heading", 6)]["id"])
        self.assertEqual(by[("paragraph", 26)]["parentUnitId"], by[("heading", 6)]["id"])   # '# not a heading' sat in ~~~
        ids = {u["id"] for u in units}
        self.assertTrue(all(u["parentUnitId"] in ids for u in units if u["parentUnitId"]))   # parents resolve to real units
        sibling = {(u["kind"], u["startLine"]): u for u in si.units("A", ["## a", "x", "## b", "y"])}
        self.assertIsNone(sibling[("heading", 3)]["parentUnitId"])                      # a sibling is not a child

    def test_an_empty_table_cell_is_explicit_not_missing(self):
        cells = [u for u in si.units("A", DOC) if u["kind"] == "table_cell"]
        self.assertEqual([(u["row"], u["column"]) for u in cells if u["empty"]], [(1, 1)])
        self.assertEqual(len([u for u in cells if u["row"] == 1]), 2)

    def test_cells_carry_column_spans_that_match_the_source_text(self):
        for u in si.units("A", DOC):
            if u["kind"] == "table_cell" and not u["empty"]:
                text = DOC[u["startLine"] - 1][u["startColumn"] - 1:u["endColumn"] - 1]
                self.assertEqual(text, "clk" if u["column"] == 0 and u["row"] == 1 else text.strip())
        cell = [u for u in si.units("A", DOC) if u["kind"] == "table_cell" and (u["row"], u["column"]) == (2, 1)][0]
        self.assertEqual(DOC[cell["startLine"] - 1][cell["startColumn"] - 1:cell["endColumn"] - 1], "reset")

    def test_ids_are_unique_stable_under_insertion_and_deterministic(self):
        first = si.units("A", DOC)
        self.assertEqual(first, si.units("A", DOC))
        ids = [u["id"] for u in first]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual([u["ordinal"] for u in first], list(range(1, len(first) + 1)))
        shifted = si.units("A", ["新しい段落", ""] + DOC)
        old = {u["id"] for u in first}
        self.assertTrue(old <= {u["id"] for u in shifted}, "inserting one paragraph must not rename the others")
        dup = si.units("A", ["same", "", "same"])
        self.assertEqual(len({u["id"] for u in dup}), 2)                                     # equal text, still two units

    def test_an_unclosed_fence_runs_to_the_end_and_nothing_is_dropped(self):
        self.assertEqual(self.kinds(["text", "```", "code", "more"]), [("paragraph", 1, 1), ("code_block", 2, 4)])

    def test_a_fence_line_with_trailing_text_does_not_close_the_block(self):
        self.assertEqual(self.kinds(["```", "code", "``` info", "still code", "```", "after"]), [("code_block", 1, 5), ("paragraph", 6, 6)])

    def test_a_multi_paragraph_footnote_is_one_unit(self):
        self.assertEqual(self.kinds(["[^1]: first", "", "    second paragraph", "", "after"]), [("footnote", 1, 3), ("paragraph", 5, 5)])

    def test_tables_without_outer_pipes_or_a_trailing_pipe_are_still_tables(self):
        self.assertEqual([k for k, *_ in self.kinds(["a | b", "--|--", "1 | 2", "3 | 4"])],
                         ["table_header", "table_header"] + ["table_cell"] * 4)
        self.assertEqual([k for k, *_ in self.kinds(["|a|b|", "|-|-|", "| 1 | 2"])], ["table_header"] * 2 + ["table_cell"] * 2)

    def test_an_escaped_pipe_stays_inside_its_cell(self):
        cells = [u for u in si.units("A", ["|a|b|", "|-|-|", r"|x \| y|z|"]) if u["kind"] == "table_cell"]
        self.assertEqual(len(cells), 2)
        self.assertEqual(cells[0]["endColumn"] - cells[0]["startColumn"], len(r"x \| y"))

    def test_pipe_escaping_uses_backslash_parity(self):
        row = "| a" + "\\" * 2 + "| b" + "\\" * 3 + "|c | d |"
        cells = [u for u in si.units("A", ["|a|b|", "|-|-|", row]) if u["kind"] == "table_cell"]
        values = [row[u["startColumn"]-1:u["endColumn"]-1] for u in cells]
        self.assertEqual(values, ["a" + "\\" * 2, "b" + "\\" * 3 + "|c", "d"])

    def test_inline_code_pipe_stays_in_the_viewers_cell(self):
        row = "| `a|b` | `x` and y | end |"
        cells = [u for u in si.units("A", ["|a|b|c|", "|-|-|-|", row]) if u["kind"] == "table_cell"]
        self.assertEqual([row[u["startColumn"]-1:u["endColumn"]-1] for u in cells],
                         ["`a|b`", "`x` and y", "end"])

    def test_thematic_breaks_and_blank_lines_are_not_units_but_every_other_line_is(self):
        self.assertEqual(self.kinds(["a", "---", "b", "***", "", "> quote", "<!-- c -->"]),
                         [("paragraph", 1, 1), ("paragraph", 3, 3), ("paragraph", 6, 7)])

    def test_no_non_blank_line_outside_a_unit_except_rules_and_table_rule_rows(self):
        for lines in (DOC, ["# h", "setext", "======", "text", "", "1. x", "   y", "\t- tab", "|a|", "|-|", "|1|"]):
            covered = set()
            for u in si.units("A", lines):
                covered.update(range(u["startLine"], u["endLine"] + 1))
            missing = [n for n, text in enumerate(lines, 1) if text.strip() and n not in covered
                       and not si.THEMATIC.match(text) and not (si.TABLE_RULE.match(text) and "-" in text)]
            self.assertEqual(missing, [], lines)

    def test_empty_document_has_no_units_and_a_heading_alone_is_one(self):
        self.assertEqual(si.units("A", []), [])
        self.assertEqual(self.kinds(["# only", "", "## headings"]), [("heading", 1, 1), ("heading", 3, 3)])

    def test_content_digest_changes_with_the_text_including_headings(self):
        self.assertNotEqual(si.units("A", ["one"])[0]["contentDigest"], si.units("A", ["two"])[0]["contentDigest"])
        self.assertNotEqual(si.build("A", ["# Reset clears FIFO"], [])["inventoryDigest"],
                            si.build("A", ["# Reset keeps FIFO"], [])["inventoryDigest"])


class Disposition(unittest.TestCase):
    def mark(self, lines, anchors):
        return {(r["kind"], r["startLine"], r.get("column")): r for r in si.mark(si.units("A", lines), anchors)}

    def test_an_anchor_must_contain_the_whole_unit_to_extract_it(self):
        lines = ["- a", "  b", "  c", "  d"]
        full = self.mark(lines, [("ANC", span(1, 4, lines=lines))])
        self.assertEqual(full[("list_item", 1, None)]["disposition"], "extracted")
        part = self.mark(lines, [("ANC", span(1, 1, lines=lines))])
        self.assertEqual(part[("list_item", 1, None)]["disposition"], "partial")        # one line of four is not the item
        self.assertEqual(part[("list_item", 1, None)]["anchorRefs"], ["ANC"])

    def test_an_anchor_on_one_cell_does_not_extract_the_other_cells_of_the_row(self):
        lines = ["|a|b|", "|-|-|", "|one|two|"]
        row = self.mark(lines, [("ANC", span(3, 3, 2, 5, lines))])                       # covers 'one' only
        self.assertEqual(row[("table_cell", 3, 0)]["disposition"], "extracted")
        self.assertEqual(row[("table_cell", 3, 1)]["disposition"], "unprocessed")

    def test_an_anchor_touching_only_the_neighbour_does_not_cover_it(self):
        lines = ["a", "", "b"]
        rows = self.mark(lines, [("ANC", span(2, 2, 1, 1, lines))])
        self.assertEqual({r["disposition"] for r in rows.values()}, {"unprocessed"})

    def test_a_heading_is_extracted_only_by_an_anchor_that_contains_it(self):
        lines = ["## Reset clears FIFO", "body"]
        rows = self.mark(lines, [("ANC", span(2, 2, lines=lines))])
        self.assertEqual(rows[("heading", 1, None)]["disposition"], "unprocessed")
        self.assertEqual(rows[("paragraph", 2, None)]["disposition"], "extracted")

    def test_more_than_50_candidates_never_hide_the_unprocessed_units(self):
        lines = []
        for n in range(120):
            lines += [f"段落{n}", ""]
        anchors = [(f"ANC-{n}", span(2 * n + 1, 2 * n + 1, lines=lines)) for n in range(60)]
        built = si.build("A", lines, anchors)
        self.assertEqual(built["unitCount"], 120)
        self.assertEqual(built["unprocessed"], 60)
        self.assertEqual(built["dispositions"], {"extracted": 60, "unprocessed": 60})
        self.assertFalse(built["complete"])

    def test_a_partial_unit_keeps_the_inventory_incomplete(self):
        lines = ["- a", "  b"]
        built = si.build("A", lines, [("X", span(1, 1, lines=lines))])
        self.assertEqual(built["dispositions"], {"partial": 1})
        self.assertFalse(built["complete"])
        self.assertTrue(si.build("A", lines, [("X", span(1, 2, lines=lines))])["complete"])

    def test_it_becomes_complete_only_when_every_unit_is_covered(self):
        lines = ["a", "", "b"]
        one = [("X", span(1, 1, lines=lines))]
        self.assertFalse(si.build("A", lines, one)["complete"])
        self.assertTrue(si.build("A", lines, one + [("Y", span(3, 3, lines=lines))])["complete"])
        self.assertFalse(si.build("A", [], [])["complete"])             # nothing inventoried is never 'complete'

    def test_a_table_cell_names_its_row_and_column_headers(self):
        lines = ["|信号|意味|", "|---|---|", "|clk|同期|"]
        cell = self.mark(lines, [])[("table_cell", 3, 1)]
        self.assertEqual((cell["rowHeader"], cell["columnHeader"]), ("clk", "意味"))
        self.assertEqual(cell["diagnostics"], [])

    def test_a_row_with_another_cell_count_is_flagged_instead_of_guessed(self):
        lines = ["|信号|意味|", "|---|---|", "|clk|"]
        cell = self.mark(lines, [])[("table_cell", 3, 0)]
        self.assertEqual(cell["diagnostics"], ["table_shape_mismatch"])
        self.assertEqual(cell["columnHeader"], "信号")
        self.assertNotIn(("table_cell", 3, 1), self.mark(lines, []))

    def test_each_unit_carries_its_processing_state_and_an_unclassified_disposition(self):
        lines = ["- a", "  b", "tail"]
        rows = si.mark(si.units("A", lines), [("ANC", span(1, 2, lines=lines))])
        states = {r["kind"] + str(r["startLine"]): r["processingState"] for r in rows}
        self.assertEqual(states, {"list_item1": "candidate_extracted", "paragraph3": "unprocessed"})
        item = rows[0]
        self.assertEqual(item["sourceDisposition"], dict(unitId=item["id"], requirementRefs=["ANC"],
                         classification="unclassified", reason=None, reviewRef=None))
        partial = si.mark(si.units("A", lines), [("ANC", span(1, 1, lines=lines))])[0]
        self.assertEqual(partial["processingState"], "needs_review")


class IndexedLineWindows(unittest.TestCase):
    def test_inventory_matches_eager_input_across_blocks(self):
        lines = ["# Header", ""] + ["paragraph " + str(i) if i % 3 else "" for i in range(210)]
        lines += ["", "```sv"] + ["assign a = b;"] * 45 + ["```", "", "| A | B |", "| --- | --- |", "| x | y |"]

        class Source:
            def __init__(self):
                self.lines = len(lines)

            def read(self, first, size):
                # Exercise adaptive reads as well as the parser's lookahead.
                if size > 7:
                    raise ValueError("Line window exceeds 1 MiB")
                return lines[first - 1:first - 1 + size]

        windows = si.IndexedLines(Source())
        windows.CACHE_BLOCKS = 2
        self.assertEqual(si.build("A", windows, []), si.build("A", lines, []))
        self.assertLessEqual(len(windows.blocks), 2)
        self.assertEqual(windows[-2:], lines[-2:])
        with self.assertRaises(IndexError):
            _ = windows[len(lines)]

    def test_paged_inventory_matches_eager_including_filtered_pages(self):
        lines = ["# FIFO", "", "Read condition", "", "Read condition", "", "| A | B |",
                 "| --- | --- |", "| x | y |", "", "```sv", "assign x = y;", "```"]
        anchors = [("A", span(1, 1, lines=lines)), ("B", span(3, 3, lines=lines))]
        eager = si.build("ART", lines, anchors)
        paged = si.build_paged("ART", lines, anchors)
        store = paged.pop("pages")
        try:
            self.assertEqual(paged, {k: v for k, v in eager.items() if k != "units"})
            for state in (None, "extracted", "partial", "unprocessed"):
                expected = [row for row in eager["units"] if state is None or row["disposition"] == state]
                found = []
                for offset in range(0, len(expected) + 2, 2):
                    rows, total = store.page(offset, 2, state)
                    self.assertEqual(total, len(expected))
                    found.extend(rows)
                self.assertEqual(found, expected)
        finally:
            store.close()

    def test_inventory_pages_stream_adjacent_records_without_reseeking(self):
        store = si.InventoryPages()
        self.addCleanup(store.close)
        for i in range(500):
            store.append(dict(id=str(i), kind='paragraph',
                              disposition='extracted' if i % 2 == 0 else 'unprocessed'))
        class CountSeeks:
            def __init__(self, stream):
                self.stream, self.seeks = stream, 0
            def seek(self, *args):
                self.seeks += 1
                return self.stream.seek(*args)
            def __getattr__(self, key):
                return getattr(self.stream, key)
        reader = store.file = CountSeeks(store.file)
        rows, total = store.page(100, 200)
        self.assertEqual((total, [r['id'] for r in rows]), (500, list(map(str, range(100, 300)))))
        self.assertEqual(reader.seeks, 1)
        reader.seeks = 0
        rows, total = store.page(0, 10, 'extracted')
        self.assertEqual((total, [r['id'] for r in rows]), (250, list(map(str, range(0, 20, 2)))))
        self.assertEqual(reader.seeks, 10)

    def test_empty_paged_inventory_is_incomplete(self):
        paged = si.build_paged("ART", [], [])
        try:
            self.assertFalse(paged["complete"])
            self.assertEqual(paged["pages"].page(0, 5), ([], 0))
        finally:
            paged["pages"].close()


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
        self.assertEqual(data["unprocessed"], sum(1 for u in data["units"] if u["disposition"] != "extracted"))
        self.assertTrue(all(u["anchorRefs"] for u in data["units"] if u["disposition"] in ("extracted", "partial")))
        self.assertEqual(data["unavailableArtifacts"], [])

    def test_paging_returns_every_unit_once(self):
        _, first = self.get(artifact="ART-SPEC", limit="50")
        seen, body = [u["id"] for u in first["data"]["units"]], first
        while body["nextCursor"]:
            _, body = self.get(artifact="ART-SPEC", limit="50", cursor=body["nextCursor"])
            seen += [u["id"] for u in body["data"]["units"]]
        self.assertEqual(len(seen), first["data"]["unitCount"])
        self.assertEqual(len(seen), len(set(seen)))

    def test_inventory_pages_do_not_rescan_all_snapshot_records(self):
        class CountItems(dict):
            scans = 0

            def items(self):
                self.scans += 1
                return super().items()

        view = View(self.model)
        view.records = CountItems(view.records)
        query = dict(self.q, artifact="ART-SPEC", limit="2")
        code, first = view.get("/api/v1/source-inventory", query)
        self.assertEqual(code, 200, first)
        code, second = view.get("/api/v1/source-inventory", dict(query, cursor=first["nextCursor"]))
        self.assertEqual(code, 200, second)
        self.assertEqual(view.records.scans, 0)

    def test_disposition_filter_preserves_totals_and_cursor_scope(self):
        _, all_units = self.get(artifact="ART-SPEC", limit="500")
        for state in ("extracted", "partial", "unprocessed"):
            code, body = self.get(artifact="ART-SPEC", disposition=state, limit="2")
            self.assertEqual(code, 200, body)
            found = list(body["data"]["units"])
            cursor = body["nextCursor"]
            if cursor:
                self.assertEqual(self.get(artifact="ART-SPEC", disposition="extracted" if state != "extracted"
                                          else "partial", limit="2", cursor=cursor)[0], 400)
            while cursor:
                code, body = self.get(artifact="ART-SPEC", disposition=state, limit="2", cursor=cursor)
                self.assertEqual(code, 200, body)
                found.extend(body["data"]["units"])
                cursor = body["nextCursor"]
            self.assertEqual(found, [u for u in all_units["data"]["units"] if u["disposition"] == state])
            self.assertEqual(body["data"]["unitCount"], all_units["data"]["unitCount"])
        self.assertEqual(self.get(artifact="ART-SPEC", disposition="invalid")[0], 400)

    def test_missing_unknown_and_non_specification_artifacts_are_rejected(self):
        self.assertEqual(self.get()[0], 400)
        self.assertEqual(self.get(artifact="ART-NOPE")[0], 404)
        self.assertEqual(self.get(artifact="ART-RTL")[0], 422)

    def test_an_anchor_without_a_usable_span_is_ignored_not_a_server_error(self):
        view = View(self.model)
        broken = [rid for rid, r in view.records.items() if r.get("kind") == "Anchor" and r.get("artifact") == "ART-SPEC"][:2]
        self.assertTrue(broken)
        view.records = dict(view.records)
        view.records[broken[0]] = {k: v for k, v in view.records[broken[0]].items() if k != "snapshot"}
        view.records[broken[1]] = dict(view.records[broken[1]], snapshot={"span": {"startLine": "x"}})
        code, body = view.get("/api/v1/source-inventory", {"profile": self.model.profile, "snapshot": view.snapshot, "artifact": "ART-SPEC", "limit": "500"})
        self.assertEqual(code, 200, body)

    def test_an_unreadable_specification_keeps_a_complete_inventory_incomplete(self):
        def complete_inventory(view):
            real = view._source_inventory

            def run(artifact, source):
                return dict(real(artifact, source), complete=True, unprocessed=0)
            view._source_inventory = run
            return view
        query = {"profile": self.model.profile, "artifact": "ART-SPEC", "limit": "5"}
        view = complete_inventory(View(self.model))
        code, body = view.get("/api/v1/source-inventory", dict(query, snapshot=view.snapshot))
        self.assertEqual(code, 200, body)
        self.assertTrue(body["data"]["complete"])
        self.assertEqual(body["data"]["unavailableArtifacts"], [])

        model = copy.copy(self.model)
        model.records = dict(model.records, **{"ART-UNREADABLE": {"kind": "Artifact", "artifactKind": "spec", "title": "Unreadable"}})
        view = complete_inventory(View(model))
        code, body = view.get("/api/v1/source-inventory", dict(query, snapshot=view.snapshot))
        self.assertEqual(code, 200, body)
        self.assertEqual(body["data"]["unavailableArtifacts"], ["ART-UNREADABLE"])
        self.assertFalse(body["data"]["complete"])

    def test_a_snapshot_mismatch_is_a_retryable_conflict(self):
        code, body = self.view.get("/api/v1/source-inventory", {"profile": self.model.profile, "snapshot": "0" * 64, "artifact": "ART-SPEC"})
        self.assertEqual(code, 409)
        self.assertTrue(body["retryable"])


if __name__ == "__main__":
    unittest.main()
