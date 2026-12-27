import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from add_scale_reviews import add_reviews
from generate_scale_project import generate
import model_loader
import reviews


class ScaleReviewTests(unittest.TestCase):
    def test_synthetic_reviews_resolve_through_normal_contract(self):
        with TemporaryDirectory() as tmp:
            project = generate(Path(tmp) / "fixture", 4, 50, 10, bundle_size=500)
            self.assertEqual(add_reviews(project, 2), 2)
            model = model_loader.load(project, allow_bundles=True)
            self.assertFalse(model.fatal, model.diagnostics)
            self.assertEqual(len(model.reviews), 2)
            for key, review in model.reviews.items():
                self.assertEqual(review["reviewer"], "SYNTHETIC-BENCHMARK")
                self.assertEqual(reviews.describe(model, model.records[key])["reviewState"], "approved")
            with self.assertRaises(ValueError):
                add_reviews(project, 1)

    def test_refuses_non_benchmark_project(self):
        with self.assertRaises(ValueError):
            add_reviews(Path(__file__).resolve().parents[2] / "examples/sync_fifo", 1)


if __name__ == "__main__":
    unittest.main()
