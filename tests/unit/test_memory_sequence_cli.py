import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from sael.core.memory_sequence import main
from test_memory_contract import mem


class MemorySequenceCliTests(unittest.TestCase):
    def test_scope_and_jsonl_output(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'sequence.json'
            path.write_text(json.dumps(dict(snapshot='S', profile='P', memory=mem(), initial={'3': 7},
                cycles=[dict(cycle=0, accesses=[dict(port='R', op='read', address=3)])])), encoding='utf-8')
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(main([str(path), '--snapshot', 'S', '--profile', 'P']), 0)
            row = json.loads(output.getvalue())
            self.assertEqual(row['prediction']['reads']['R'], ['value', 7])
            with redirect_stderr(io.StringIO()):
                self.assertEqual(main([str(path), '--snapshot', 'old', '--profile', 'P']), 2)
