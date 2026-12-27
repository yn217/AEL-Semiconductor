import unittest
from pathlib import Path
from unittest.mock import patch

import model_loader
import serve


class CompactReviewDisplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = model_loader.load(Path(__file__).resolve().parents[2] / "examples/sync_fifo")

    def test_digest_is_computed_only_for_requested_records(self):
        with patch.object(self.model, "target_digest", wraps=self.model.target_digest) as digest:
            compact = list(serve.display_records(self.model, compact_reviews=True))
            digest.assert_not_called()
            targets = [next(r for r in compact if r["kind"] == kind)
                       for kind in ("Trace", "VerificationPattern")]
            self.assertEqual(len(targets), 2)
            self.assertTrue(all("targetDigest" not in r for r in targets))
            restored = serve.review_wire_records(self.model, targets)
            self.assertEqual(digest.call_count, 2)
            self.assertEqual(serve.review_wire_records(self.model, restored), restored)
            self.assertEqual(digest.call_count, 2)
        full = {r["id"]: r for r in serve.display_records(self.model)}
        for row in restored:
            self.assertEqual(row, full[row["id"]])
        self.assertTrue(all("targetDigest" not in r for r in targets))


if __name__ == "__main__":
    unittest.main()
