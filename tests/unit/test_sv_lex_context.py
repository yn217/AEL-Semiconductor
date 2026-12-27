import io
import re
from pathlib import Path
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from source_index import Changed, Source, version
from sv_lex_context import scan_line, state_change_offset, STATE_CHANGE


class SvContextTest(unittest.TestCase):
    def test_state_change_offset_matches_regex(self):
        for raw in (b'', b'assign x = y;', b'/* block', b'"str"', b'\\name ',
                    b'// ignored " then /*', b'abc\n/* open'):
            match = STATE_CHANGE.search(raw)
            self.assertEqual(state_change_offset(raw), match.start() if match else -1)

    def test_concurrent_cold_scans_reuse_checkpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'shared.sv'
            path.write_bytes(b'/* open\n' + b'body\n' * 700 + b'*/\n')
            source = Source(path, version(path.stat()))
            entered, release, second_started = Event(), Event(), Event()
            guard, count = Lock(), [0]

            def scan(stream, state):
                with guard:
                    count[0] += 1
                    first = count[0] == 1
                if first:
                    entered.set()
                    if not release.wait(5):
                        raise TimeoutError('scan gate')
                return scan_line(stream, state)

            def second():
                second_started.set()
                return source.sv_context(600)

            with patch('sv_lex_context.scan_line', side_effect=scan), ThreadPoolExecutor(2) as pool:
                a = pool.submit(source.sv_context, 600)
                self.assertTrue(entered.wait(5))
                b = pool.submit(second)
                self.assertTrue(second_started.wait(5))
                release.set()
                self.assertEqual(a.result(), b.result())
            # The second reader starts at the checkpoint on line 513.
            self.assertEqual(count[0], 599 + 87)

    def test_comment_blocks_skip_line_scans_only_in_normal_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'comments.sv'
            path.write_bytes(b'  // " /* ignored\r\n' * 1024 + b'/* open\n' +
                             b'// */ still inside block\n' + b'next\n')
            source = Source(path, version(path.stat()))
            with patch('sv_lex_context.scan_line', wraps=scan_line) as scan:
                self.assertEqual(source.sv_context(1025), dict(block=False, string=False))
                self.assertEqual(scan.call_count, 0)
                self.assertEqual(source.sv_context(1026), dict(block=True, string=False))
                self.assertEqual(source.sv_context(1027), dict(block=False, string=False))
                self.assertGreater(scan.call_count, 0)

    def test_comment_looking_lines_inside_block_are_scanned(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'nested.sv'
            path.write_bytes(b'/* open\n' + b'body\n' * 255 + b'// */\n' * 256 + b'next\n')
            source = Source(path, version(path.stat()))
            self.assertEqual(source.sv_context(257), dict(block=True, string=False))
            self.assertEqual(source.sv_context(513), dict(block=False, string=False))

    def test_lookahead_stops_before_code_and_multiline_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'mixed.sv'
            path.write_bytes(b'// comment\n' * 900 + b'/* open\n' + b'// body\n' * 500 +
                             b'*/\n' + b'// tail\n' * 900 + b'next\n')
            stamp = version(path.stat())
            fast, slow = Source(path, stamp), Source(path, stamp)
            for line in (901, 902, 1025, 1402, 1403, 2203, 2303):
                actual = fast.sv_context(line)
                with patch('source_index.SV_CONTEXT_LOOKAHEAD_BLOCKS', 1):
                    expected = slow.sv_context(line)
                self.assertEqual(actual, expected, line)

    def test_neutral_code_lookahead_preserves_multiline_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'code.sv'
            path.write_bytes(b'assign x = a / b; // note\n' * 1800 + b'/* start\n' +
                             b'body\n' * 300 + b'*/\n' + b'assign y = 1;\n')
            stamp = version(path.stat())
            fast, slow = Source(path, stamp), Source(path, stamp)
            for line in (257, 1025, 1801, 1802, 2049, 2102, 2103):
                actual = fast.sv_context(line)
                with patch('sv_lex_context.state_change_offset', return_value=0):
                    expected = slow.sv_context(line)
                self.assertEqual(actual, expected, line)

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
