import json
from hashlib import sha256
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from resolver import resolve, source_map
from source_index import open_source

FIFO = ROOT / "examples/sync_fifo"


def record(path):
    return json.loads(path.read_text("utf8"))


class ResolverTest(unittest.TestCase):
    def test_cold_multiline_macro_definition_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, new = Path(tmp) / 'old.sv', Path(tmp) / 'new.sv'
            directive = '`define BODY ' + chr(92) + '\nassign x = y;'
            old.write_text(directive + '\n', encoding='utf8')
            baseline = open_source(old)
            anchor = dict(locator=dict(type='range', textHash=sha256(directive.encode()).hexdigest()),
                          snapshot=dict(contentHash=baseline.hash, span=dict(startLine=1, startColumn=1,
                                        endLine=2, endColumn=14)))
            new.write_text('// moved\n' + directive + '\n', encoding='utf8')
            with patch('resolver._known', {}):
                result = resolve(open_source(new), anchor)
            self.assertEqual(result['status'], 'resolved')
            self.assertEqual(result['span']['startLine'], 2)

    def test_cold_macro_definition_relocates_only_directive(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, new = Path(tmp) / 'old.sv', Path(tmp) / 'new.sv'
            directive = '`define BODY assign x = y;'
            old.write_text(directive + '\n', encoding='utf8')
            baseline = open_source(old)
            anchor = dict(locator=dict(type='range', textHash=sha256(directive.encode()).hexdigest()),
                          snapshot=dict(contentHash=baseline.hash, span=dict(startLine=1, startColumn=1,
                                        endLine=1, endColumn=len(directive) + 1)))
            new.write_text('// moved\n' + directive + '\n', encoding='utf8')
            with patch('resolver._known', {}):
                self.assertEqual(resolve(open_source(new), anchor)['span']['startLine'], 2)

    def test_source_map_excludes_macro_body_on_later_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'macro.sv'
            path.write_text('`define BODY ' + chr(92) + '\nassign hidden = x;\nassign visible = y;\n', encoding='utf8')
            source = open_source(path)
            self.assertEqual(list(source_map(source, 2, 1)), [])
            self.assertEqual(next(source_map(source, 3, 1))[0], 'assign')

    def test_hash_only_relocation_cannot_prove_uniqueness(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / "old.sv"
            old.write_text("assign x = y;\n", encoding="utf8")
            baseline = open_source(old)
            statement = "assign x = y;"
            anchor = dict(locator=dict(type="range", textHash=sha256(statement.encode()).hexdigest()),
                          snapshot=dict(contentHash=baseline.hash, span=dict(
                              startLine=1, startColumn=1, endLine=1, endColumn=len(statement)+1)))
            new = Path(tmp) / "new.sv"
            new.write_text(statement + "\n  " + statement + "\n", encoding="utf8")
            with patch("resolver._known", {}):
                result = resolve(open_source(new), anchor)
            self.assertEqual(result["status"], "ambiguous")
            self.assertIsNone(result["span"])
            new.write_text("// moved\n  " + statement + "\n", encoding="utf8")
            with patch("resolver._known", {}):
                result = resolve(open_source(new), anchor)
            self.assertEqual(result["status"], "resolved")
            self.assertEqual(result["span"]["startColumn"], 3)

    def test_page_lexical_context_and_markdown_cell_coordinates(self):
        with tempfile.TemporaryDirectory() as tmp:
            md = Path(tmp) / "spec.md"
            md.write_text('```sv\n| hidden |\n```\n| 😀 | `a|b` | x\\|y |\n', encoding="utf8")
            source = open_source(md)
            self.assertEqual(list(source_map(source, 2, 1)), [])
            cells = list(source_map(source, 4, 1))
            self.assertEqual([(s['startColumn'], s['endColumn']) for _, s in cells],
                             [(3, 4), (7, 12), (15, 19)])
            sv = Path(tmp) / "code.sv"
            sv.write_text('/*\nassign hidden = a;\n*/\nassign visible = b;\n', encoding="utf8")
            source = open_source(sv)
            self.assertEqual(list(source_map(source, 2, 1)), [])
            self.assertEqual(next(source_map(source, 4, 1))[0], 'assign')

    def test_multiline_relocation_after_indentation_shift(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / 'old.sv'
            old.write_text('  assign a =\n b;\n', encoding='utf8')
            baseline = open_source(old)
            anchor = dict(locator=dict(type='range', textHash=sha256(b'assign a =\n b;').hexdigest()),
                          snapshot=dict(contentHash=baseline.hash, span=dict(startLine=1, startColumn=3,
                                      endLine=2, endColumn=4)))
            self.assertEqual(resolve(baseline, anchor)['status'], 'resolved')
            new = Path(tmp) / 'new.sv'
            new.write_text('// moved\n      assign a =\n b;\n', encoding='utf8')
            with patch('resolver._known', {}):
                result = resolve(open_source(new), anchor)
            self.assertEqual(result['span'], dict(startLine=2, startColumn=7, endLine=3, endColumn=4))
            new.write_text('assign a =\n b;\n  assign a =\n b;\n', encoding='utf8')
            with patch('resolver._known', {}):
                result = resolve(open_source(new), anchor)
            self.assertEqual(result['status'], 'ambiguous')
            self.assertIsNone(result['span'])
            new.write_text('/*\n      assign a =\n b;\n*/\n', encoding='utf8')
            self.assertIsNone(resolve(open_source(new), anchor)['span'])

    def test_multiline_relocation_ignores_inline_block_comment(self):
        with tempfile.TemporaryDirectory() as tmp:
            original = Path(tmp) / "original.sv"
            original.write_text("          assign a =\n b;\n", encoding="utf8")
            baseline = open_source(original)
            anchor = {"locator": {"type": "range", "textHash": sha256(b"assign a =\n b;").hexdigest()},
                      "snapshot": {"contentHash": baseline.hash, "span": {
                          "startLine": 1, "startColumn": 11, "endLine": 2, "endColumn": 4}}}
            edited = Path(tmp) / "edited.sv"
            edited.write_text("wire x; /*assign a =\n b;*/ wire y;\n", encoding="utf8")
            result = resolve(open_source(edited), anchor)
            self.assertEqual(result["status"], "changed")
            self.assertIsNone(result["span"])
            edited.write_text("// moved\n          assign a =\n b;\n", encoding="utf8")
            moved = resolve(open_source(edited), anchor)
            self.assertEqual(moved["status"], "resolved")
            self.assertEqual(moved["span"]["startLine"], 2)

    def test_snapshot_ranges(self):
        for path in (FIFO / ".sael/anchors").glob("*.json"):
            anchor = record(path)
            artifact = record(FIFO / ".sael/artifacts" / (anchor["artifact"] + ".json"))
            source = open_source(FIFO / artifact["path"])
            with self.subTest(path=path.name):
                self.assertEqual(resolve(source, anchor, search=False)["span"],
                                 anchor["snapshot"]["span"])

    def test_relocation(self):
        anchor = record(FIFO / ".sael/anchors/ANC-RTL-WR-ACCEPT.json")
        original = FIFO / "rtl/sync_fifo.sv"
        self.assertEqual(resolve(open_source(original), anchor)["status"], "resolved")
        text = original.read_text("utf8")
        line = text.splitlines()[25]
        with tempfile.TemporaryDirectory() as tmp:
            def edited(name, data):
                path = Path(tmp) / (name + ".sv")
                path.write_text(data, encoding="utf8")
                return open_source(path)

            moved = edited("moved", "// 移動\n" + text)
            with patch.object(moved, "read", side_effect=AssertionError), \
                 patch("resolver._windows", side_effect=AssertionError):
                self.assertEqual(resolve(moved, anchor, search=False)["status"], "changed")
            self.assertEqual(resolve(moved, anchor)["span"]["startLine"], 27)
            ten = edited("ten", "".join("// c%d\n" % i for i in range(10)) + text)
            result = resolve(ten, anchor)
            self.assertEqual(result["status"], "resolved")
            self.assertEqual(result["span"]["startLine"], anchor["snapshot"]["span"]["startLine"] + 10)
            self.assertEqual(len(result["candidates"]), 1)
            duplicate = edited("duplicate", text.replace(line, line + "\n  " + line))
            result = resolve(duplicate, anchor)
            self.assertEqual(result["status"], "ambiguous")
            self.assertIsNone(result["span"])
            self.assertEqual(len(result["candidates"]), 2)
            missing = edited("missing", text.replace(line + "\n", ""))
            self.assertEqual(resolve(missing, anchor)["status"], "missing")
            comments = edited("comment", text.replace(line, "/*\n" + line + "\n*/"))
            self.assertEqual(resolve(comments, anchor)["status"], "missing")
            changed = edited("changed", text.replace("&& !full;", "&& full;"))
            self.assertEqual(resolve(changed, anchor)["status"], "changed")

    def test_maps(self):
        source = open_source(FIFO / "rtl/sync_fifo.sv")
        kind, span = next(source_map(source, 26, 1))
        self.assertEqual(kind, "assign")
        self.assertEqual((span["startColumn"], span["endColumn"]), (3, 46))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "spec.md"
            path.write_bytes("日本語。次。𠮷。\r\n| 入力 | 出力 |\r\n".encode())
            spans = list(source_map(open_source(path)))
            self.assertEqual([s["startColumn"] for _, s in spans], [1, 5, 7, 3, 8])
            self.assertEqual(spans[-1][0], "cell")


if __name__ == "__main__":
    unittest.main()
