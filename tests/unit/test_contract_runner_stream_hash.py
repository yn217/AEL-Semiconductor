import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sael.analysis.contract_runner_plan import git_blob_sha1, git_file_blob_sha1


class GitBlobStreamingTests(unittest.TestCase):
    def test_git_blob_header_and_large_file_match(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'source.sv'
            for content in (b'', b'module x; endmodule\n' * 150000):
                path.write_bytes(content)
                with patch.object(Path, 'read_bytes', side_effect=AssertionError('whole-file read')):
                    self.assertEqual(git_file_blob_sha1(path), git_blob_sha1(content))
