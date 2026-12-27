import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from generate_scale_project import generate
import model_loader


class ScaleApprovedLinksTest(unittest.TestCase):
    def test_all_links_have_current_synthetic_approvals(self):
        with TemporaryDirectory() as tmp:
            project = generate(Path(tmp) / "project", 2, 12, 10, bundle_size=10,
                               benchmark_all_links=True)
            model = model_loader.load(project, allow_bundles=True)
            self.assertFalse(model.fatal, model.diagnostics)
            expected = {f"TR-SCALE-{i:06d}-{j}" for i in range(2) for j in range(5)}
            self.assertEqual(set(model.reviews), expected)
            self.assertTrue(all(r["decision"] == "approved" for r in model.reviews.values()))


if __name__ == "__main__":
    unittest.main()
