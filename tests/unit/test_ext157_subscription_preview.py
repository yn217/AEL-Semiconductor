import importlib.util
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[2] / "tools" / "ext157_subscription_preview.py"
spec = importlib.util.spec_from_file_location("ext157_subscription_preview", path)
preview = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preview)


class SubscriptionPreviewTest(unittest.TestCase):
    def test_fake_routes_are_read_only(self):
        results = preview.run_fixture()
        self.assertEqual({k: v["status"] for k, v in results.items()}, {
            "available": "available", "unconnected": "unconnected",
            "out-of-terms": "out-of-terms", "unsupported": "blocked",
            "paid-fallback": "blocked",
        })
        self.assertEqual(results["available"]["capabilities"],
                         ["local-bundle-export", "answer-import"])
        for result in results.values():
            self.assertFalse(result["sent"])
            self.assertEqual(result["billing"], "none")
        self.assertEqual(results, preview.run_fixture())


if __name__ == "__main__":
    unittest.main()
