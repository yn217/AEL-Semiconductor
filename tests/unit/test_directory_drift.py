import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import dir08_path_map as paths


class DirectoryDriftTest(unittest.TestCase):
    def test_new_files_and_missing_moved_files_are_distinguished(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = Path(directory) / "ledger.json"
            ledger.write_text(json.dumps({"entries": [{"old_path": "old.py"}, {"old_path": "keep.py"}]}),
                              encoding="utf8")
            with patch.object(paths, "_load", return_value=json.loads(ledger.read_text(encoding="utf8"))), \
                    patch.object(paths, "move_map", return_value={"old.py": ("src/new.py", "DIR-03")}):
                report = paths.drift(tracked={"old.py", "keep.py", "added.py"})
        self.assertEqual(report["missing"], ["old.py"])
        self.assertEqual(report["addedSinceBaseline"], ["added.py"])
