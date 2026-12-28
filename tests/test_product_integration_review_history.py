"""Review revisions preserve the evidence and approval originally recorded."""
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sael.core.product_integration_review import load_review_history, save_review


class ReviewHistory(unittest.TestCase):
    def test_revision_keeps_previous_and_rejects_stale_writer(self):
        review = dict(reviewId="REV-02", targetDigests={"docs/20.md": "a" * 64}, findingIds=[],
                      diffRefs=[], verification={"result": "not_run"}, approval={"state": "unapproved"})
        with tempfile.TemporaryDirectory() as directory:
            path = save_review(review, directory)
            version = hashlib.sha256(path.read_bytes()).hexdigest()
            revised = dict(review, findingIds=["F-1"], diffRefs=["commit-1"])
            save_review(revised, directory, expected_version=version)
            with self.assertRaisesRegex(ValueError, "version changed"):
                save_review(review, directory, expected_version=version)
            history = load_review_history(directory, "REV-02")
            self.assertEqual(len(history), 2)
            self.assertIn(version, {entry["version"] for entry in history})
            self.assertEqual(len(list(Path(directory).glob("*.json"))), 1)

    def test_corrupted_history_is_reported(self):
        review = dict(reviewId="REV-03", targetDigests={"docs/20.md": "b" * 64}, findingIds=[],
                      diffRefs=[], verification={"result": "not_run"}, approval={"state": "unapproved"})
        with tempfile.TemporaryDirectory() as directory:
            save_review(review, directory)
            next((Path(directory) / ".history" / "REV-03").glob("*.json")).write_bytes(b"broken")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                load_review_history(directory, "REV-03")
