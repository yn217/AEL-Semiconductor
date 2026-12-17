import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import Changed, Source, version
from sv_lex_context import scan_line


class SvContextTest(unittest.TestCase):
    def test_comments_strings_identifiers_and_crlf(self):
        lines = [
            b'assign x = "/* not a comment */"; // /*\r\n',
            b'/* block\r\n',
            b'continued */ assign x = 1;\r\n',
            b'\\escaped/*name  = 1;\r\n',
            b'"continued \\\r\n',
            b'last";\r\n',
        ]
        expected = [(False, False), (True, False), (False, False),
                    (False, False), (False, True), (False, False)]
        stream = io.BytesIO(b"".join(lines))
        state = {}
        for block, string in expected:
            state = scan_line(stream, state)
            self.assertEqual(state, dict(block=block, string=string))

    def test_long_line_delimiters_and_sparse_checkpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.sv"
            path.write_bytes(b"x\n" * 255 + b"/*" + b"x" * 65533 + b"*/\n" +
                             b"/* open\n" + b"body\n" * 260 + b"*/ end\nnext")
            source = Source(path, version(path.stat()))
            self.assertEqual(source.sv_context(257), dict(block=False, string=False))
            self.assertEqual(source.sv_context(300), dict(block=True, string=False))
            self.assertIn(257, source._sv_states)
            self.assertEqual(source.sv_context(519), dict(block=False, string=False))
            path.write_bytes(b"changed\n")
            with self.assertRaises(Changed):
                source.sv_context(2)


if __name__ == "__main__":
    unittest.main()
