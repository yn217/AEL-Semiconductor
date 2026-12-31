import json
from pathlib import Path
import shutil
import tempfile
import unittest

from jsonschema import Draft202012Validator
from sael.source import model_loader, rtl_import
from sael.source.source_index import Changed


class RtlImportTest(unittest.TestCase):
    def test_preview_publish_and_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            shutil.copytree(Path(__file__).resolve().parents[2] / "examples/sync_fifo", root,
                            ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench", "*.sqlite3"))
            source = root / "rtl/new_ip.sv"
            original = b"module new_ip; endmodule\n"
            source.write_bytes(original)
            config = (root / "sael.project.yaml").read_bytes()
            model = model_loader.load(root)
            report, records = rtl_import.plan(model, ["rtl/new_ip.sv"])
            api = json.loads((Path(__file__).resolve().parents[2] / "contracts/api/openapi.json").read_text(encoding="utf8"))
            schema = api["paths"]["/api/v1/rtl-import"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
            Draft202012Validator(dict(schema, components=api["components"])).validate(
                dict(snapshotId=model.snapshot_id, data=report))
            self.assertEqual(report["entries"][0]["state"], "new")
            self.assertFalse(report["entries"][0]["inProfileSources"])
            self.assertEqual(len(records), 1)
            with self.assertRaises(Changed):
                rtl_import.apply(model, ["rtl/new_ip.sv"], model.snapshot_id, "wrong")
            rtl_import.apply(model, ["rtl/new_ip.sv"], model.snapshot_id, report["planDigest"])
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual((root / "sael.project.yaml").read_bytes(), config)
            updated = model_loader.load(root)
            repeated, records = rtl_import.plan(updated, ["rtl/new_ip.sv"])
            self.assertEqual(repeated["entries"][0]["state"], "registered")
            self.assertFalse(records)
            source.write_bytes(b"`pragma protect begin_protected\n")
            changed = model_loader.load(root)
            report, _ = rtl_import.plan(changed, ["rtl/new_ip.sv"])
            self.assertTrue(report["entries"][0]["protected"])
            self.assertTrue(report["problems"])
            with self.assertRaises(ValueError):
                rtl_import.plan(changed, ["specs/fifo.md"])


if __name__ == "__main__":
    unittest.main()
