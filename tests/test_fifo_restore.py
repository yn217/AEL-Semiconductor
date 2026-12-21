from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.restore_fifo_run import restore


class RestoreTests(unittest.TestCase):
    def test_existing_or_nested_destination_is_rejected(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture, archive = root / "fixture", root / "archive"
            fixture.mkdir()
            archive.mkdir()
            for destination in (root, fixture / "new", archive / "new"):
                with self.assertRaisesRegex(ValueError, "Destination"):
                    restore(archive, fixture, destination)

    def test_changed_source_does_not_publish(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            destination = root / "restored"
            with patch("tools.restore_fifo_run.verify", return_value={}), \
                 patch("tools.restore_fifo_run.model_loader.load"), \
                 patch("tools.restore_fifo_run.compare_sources", return_value={"sourceMatch": False}):
                with self.assertRaisesRegex(ValueError, "source hashes differ"):
                    restore(root / "archive", root / "fixture", destination)
            self.assertFalse(destination.exists())


if __name__ == "__main__":
    unittest.main()
