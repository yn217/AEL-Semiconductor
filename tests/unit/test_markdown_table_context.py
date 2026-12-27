import sys
import random
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from source_index import markdown_table_cells, _markdown_table_cells_complex, open_source


class TableContextTests(unittest.TestCase):
    def test_context_at_header_delimiter_body_and_after_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "spec.md"
            path.write_text("| A | B |\n| --- | :---: |\n" + "| x | y |\n" * 600 +
                            "\n```\n| A | B |\n| --- | --- |\n```\n", encoding="utf8")
            source = open_source(path)
            context = lambda line: source.markdown_blocks(line, include_math=True)
            self.assertEqual(context(2)["previousCells"], 2)
            self.assertFalse(context(2)["table"])
            self.assertTrue(context(3)["table"])
            self.assertTrue(context(550)["table"])
            self.assertFalse(context(604)["table"])
            self.assertFalse(context(606)["table"])

    def test_escaped_pipes_and_code_spans(self):
        self.assertEqual(markdown_table_cells(r"| a\|b | `c|d` |"), [r" a\|b ", " `c|d` "])
        self.assertEqual(markdown_table_cells("plain"), [])

    def test_plain_fast_path_matches_complex_parser(self):
        rng = random.Random(42)
        for _ in range(3000):
            row = "".join(rng.choice(" |:abc日本語-\t") for _ in range(rng.randrange(1, 80)))
            if "|" in row:
                self.assertEqual(markdown_table_cells(row), _markdown_table_cells_complex(row), row)


if __name__ == "__main__":
    unittest.main()
