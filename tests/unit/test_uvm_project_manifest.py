import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests" / "unit"), str(ROOT)]
from sael.verification.uvm_environment_view import project_manifest, read_view
from test_uvm_environment_gui import manifest, SNAP, PROF, RUN


class ProjectManifestTest(unittest.TestCase):
    def test_project_manifest_pinned_and_rejected_when_stale(self):
        from sael.core.uvm_adapter import inspect
        from source_index import open_source
        items = inspect(open_source(ROOT / "tests/fixtures/uvm_env_view_example.sv"))["items"]
        with tempfile.TemporaryDirectory() as root:
            p = Path(root) / "analysis/uvm-run-manifests.json"
            self.assertIsNone(project_manifest(root, RUN))
            p.parent.mkdir()
            p.write_text(json.dumps(dict(manifests=[manifest()])), encoding="utf-8")
            mf = project_manifest(root, RUN)
            self.assertEqual(read_view(SNAP, PROF, "ART", items, RUN, mf)["runtime"]["status"], "ok")
            self.assertEqual(read_view("old", PROF, "ART", items, RUN, mf)["runtime"]["status"], "rejected")
            self.assertIsNone(project_manifest(root, "missing"))
            p.write_text(json.dumps(dict(manifests=[mf, mf])), encoding="utf-8")
            with self.assertRaises(ValueError):
                project_manifest(root, RUN)


if __name__ == "__main__":
    unittest.main()

