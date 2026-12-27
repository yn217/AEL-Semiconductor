import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from generate_scale_project import generate
from workbench_scale import run
import model_loader


class ScaleProjectTest(unittest.TestCase):
    def test_benchmark_review_count_is_configurable(self):
        with TemporaryDirectory() as tmp:
            project = generate(Path(tmp) / "reviewed", 3, 30, 10, bundle_size=50,
                               benchmark_reviews=True, benchmark_review_count=2)
            model = model_loader.load(project, allow_bundles=True)
            self.assertFalse(model.fatal, model.diagnostics)
            self.assertEqual(len(model.reviews), 2)
            self.assertNotIn("TR-SCALE-000002-0", model.reviews)

    def test_browser_benchmark_fixture_has_current_synthetic_reviews(self):
        with TemporaryDirectory() as tmp:
            project = generate(Path(tmp) / "reviewed", 3, 30, 10, bundle_size=50, benchmark_reviews=True)
            model = model_loader.load(project, allow_bundles=True)
            self.assertFalse(model.fatal, model.diagnostics)
            self.assertEqual(len(model.reviews), 3)
            for index in range(3):
                target = f"TR-SCALE-{index:06d}-0"
                self.assertEqual(model.reviews[target]["decision"], "approved")
                self.assertEqual(model.reviews[target]["targetDigest"], model.target_digest(target))
            self.assertEqual(len(list((project / "rtl").glob("open-*.sv"))), 30)

    def test_small_project_is_valid_and_deterministic(self):
        with TemporaryDirectory() as tmp:
            a = generate(Path(tmp) / "a", 3, 30, 10, 42)
            b = generate(Path(tmp) / "b", 3, 30, 10, 42)
            files = lambda root: {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
            self.assertEqual(files(a), files(b))
            with self.assertRaises(FileExistsError):
                generate(a, 3, 30, 10)
            model = model_loader.load(a)
            self.assertFalse(model.fatal, model.diagnostics)
            self.assertEqual(len(model.by_kind["Requirement"]), 3)
            self.assertEqual(len(model.by_kind["Trace"]), 15)
            self.assertEqual(len(model.resolved), 18)
            report = run(a, samples=3)
            self.assertEqual(report["requirements"], 3)
            self.assertEqual(report["traces"], 15)
            self.assertEqual(report["operations"]["ranges"]["samples"], 3)
            self.assertEqual(set(report["operationsReuse"]), set(report["operations"]))
            for name, summary in report["operationsReuse"].items():
                self.assertEqual(summary["samples"], 3, name)
                self.assertEqual(report["operations"][name]["samples"], 3, name)

    def test_invalid_size_does_not_create_output(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "invalid"
            with self.assertRaises(ValueError):
                generate(path, 3, 10, 10)
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
