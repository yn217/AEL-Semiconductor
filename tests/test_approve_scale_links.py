from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import model_loader
import approve_scale_links


def decisions(project):
    model = model_loader.load(project)
    return [model.reviews.get(t["id"], {}).get("decision")
            for t in model.by_kind["Trace"] if t["id"].startswith("TR-SCALE-")]


class ApproveScaleLinksTest(unittest.TestCase):
    def test_generated_links_start_unapproved_and_become_approved_only_through_reviews(self):
        with TemporaryDirectory() as tmp:
            project = Path(tmp) / "scale"
            subprocess.run([sys.executable, str(ROOT / "tests/generate_scale_project.py"), str(project),
                            "--requirements", "4", "--rtl-lines", "100", "--short-lines", "10"],
                           check=True, capture_output=True)
            before = decisions(project)
            self.assertEqual(len(before), 20)
            self.assertEqual(set(before), {None})  # candidates: an explicit click is not approved Follow
            self.assertEqual(approve_scale_links.approve_all(project, limit=7), 7)
            partial = decisions(project)
            self.assertEqual((partial.count("approved"), partial.count(None)), (7, 13))
            approve_scale_links.approve_all(project)
            self.assertEqual(set(decisions(project)), {"approved"})
            self.assertFalse(model_loader.load(project).diagnostics)

    def test_refuses_a_project_that_was_not_generated(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                approve_scale_links.approve_all(tmp)
            with self.assertRaises(ValueError):
                approve_scale_links.approve_all(ROOT / "examples" / "sync_fifo")


if __name__ == "__main__":
    unittest.main()
