"""Bounded wire reuse for immutable source windows."""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve
import source_index


class SourceWindowCacheTest(unittest.TestCase):
    def test_poll_logging_omits_request_data(self):
        handler = serve.Handler.__new__(serve.Handler)
        handler.command = "GET"
        handler.path = "/api/status?secret=value"
        with patch.object(handler, "log_message") as log:
            handler.log_request(200)
            log.assert_not_called()
            handler.log_request(409)
            log.assert_called_once_with("HTTP %s %s", "GET", 409)

    def test_reuse_checks_backing_file_on_every_hit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "rtl.sv"
            path.write_bytes(b"module a; endmodule\n")
            source = source_index.open_source(path)
            state = serve.State(SimpleNamespace(project=root))
            with patch.object(source, "read", wraps=source.read) as read:
                first = state.source_lines(source, 1)
                self.assertIs(state.source_lines(source, 1), first)
                read.assert_called_once()
                path.write_bytes(b"module changed; endmodule\n")
                with self.assertRaises(source_index.Changed):
                    state.source_lines(source, 1)
                read.assert_called_once()
