import unittest

from browse import BrowseIndex


class PatternReviewWindowTests(unittest.TestCase):
    def test_pattern_history_is_available_in_both_window_types(self):
        rows = [dict(id="REQ-A", kind="Requirement", title="A", sourceAnchors=[]),
                dict(id="VP-A", kind="VerificationPattern", title="Pattern", profiles=["default"],
                     lifecycle="draft", requirements=["REQ-A"]),
                dict(id="REV-A", kind="Review", targetId="VP-A")]
        index = BrowseIndex(rows)
        for page in (index.window("REQ-A"), index.pattern_page("REQ-A")):
            self.assertIn("REV-A", {row["id"] for row in page["records"]})


if __name__ == "__main__":
    unittest.main()
