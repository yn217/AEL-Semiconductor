import unittest
from types import SimpleNamespace
from unittest.mock import patch

from sael.review.target_queue import review_target, review_target_page


class ReviewTargetQueueTest(unittest.TestCase):
    def test_filtered_pinned_queue_and_target(self):
        model = SimpleNamespace(profile="default", records={
            "REQ-1": dict(id="REQ-1", kind="Requirement", title="FIFO"),
            "OB-1": dict(id="OB-1", kind="VerificationObligation", title="FIFO check", profileId="default"),
            "OB-2": dict(id="OB-2", kind="VerificationObligation", title="Other", profileId="other"),
            "TR-1": dict(id="TR-1", kind="Trace", title="FIFO"),
        }, target_digest=lambda key: "digest-" + key)
        with patch("sael.review.target_queue.reviews.describe", return_value={"reviewState": "stale"}):
            page = review_target_page(model, query="fifo", state="stale", kind="VerificationObligation")
            self.assertEqual([row["id"] for row in page["items"]], ["OB-1"])
            self.assertEqual(review_target(model, "REQ-1")["targetDigest"], "digest-REQ-1")
            with self.assertRaises(KeyError):
                review_target(model, "TR-1")
            with self.assertRaises(ValueError):
                review_target_page(model, size=101)
