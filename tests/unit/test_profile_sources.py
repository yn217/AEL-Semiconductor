import json
from pathlib import Path
import shutil
import tempfile
import unittest

from jsonschema import Draft202012Validator
from sael.source import model_loader, profile_sources, rtl_import
from sael.source.source_index import Changed


class ProfileSourcesTest(unittest.TestCase):
    def test_append_and_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            shutil.copytree(Path(__file__).resolve().parents[2] / "examples/sync_fifo", root,
                            ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench", "*.sqlite3"))
            source = root / "rtl/new_ip.sv"
            source.write_text("module new_ip; endmodule\n", encoding="utf8")
            model = model_loader.load(root)
            report, _ = rtl_import.plan(model, ["rtl/new_ip.sv"])
            rtl_import.apply(model, ["rtl/new_ip.sv"], model.snapshot_id, report["planDigest"])
            model = model_loader.load(root)
            config = root / "sael.project.yaml"
            before = config.read_bytes()
            report, _, _ = profile_sources.plan(model, ["rtl/new_ip.sv"])
            api = json.loads((Path(__file__).resolve().parents[2] / "contracts/api/openapi.json").read_text(encoding="utf8"))
            schema = api["paths"]["/api/v1/profile-sources"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
            Draft202012Validator(dict(schema, components=api["components"])).validate(
                dict(snapshotId=model.snapshot_id, data=report))
            with self.assertRaises(Changed):
                profile_sources.apply(model, ["rtl/new_ip.sv"], model.snapshot_id, "wrong")
            self.assertEqual(config.read_bytes(), before)
            profile_sources.apply(model, ["rtl/new_ip.sv"], model.snapshot_id, report["planDigest"])
            current = model_loader.load(root)
            self.assertEqual(current.profiles[current.profile]["orderedSources"], report["after"])
            self.assertEqual(source.read_text(encoding="utf8"), "module new_ip; endmodule\n")
            self.assertFalse(profile_sources.plan(current, ["rtl/new_ip.sv"])[0]["added"])

    def test_block_yaml_preserves_comments(self):
        raw = b"profiles:\n  - id: default\n    orderedSources:\n      - rtl/a.sv # keep\n    other: true\n"
        updated = profile_sources._append_text(raw, "default", ["rtl/b.sv"])
        self.assertIn(b"# keep\n      - \"rtl/b.sv\"\n    other", updated)
