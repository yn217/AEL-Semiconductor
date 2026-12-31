import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

path = Path(__file__).resolve().parents[2] / "src/sael/core/elaboration_acceptance_preview.py"
spec = importlib.util.spec_from_file_location("elaboration_acceptance_preview", path)
preview = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preview)


class ElaborationEvidencePreviewTest(unittest.TestCase):
    def test_platform_comparison_requires_two_os_records(self):
        record = preview.make_record()
        windows = dict(record, os="Windows")
        self.assertEqual(preview.compare_platform_records(windows, windows), "not_run")
        linux = dict(record, os="Linux")
        self.assertEqual(preview.compare_platform_records(windows, linux), "pass")
        broken = dict(linux, result=dict(record["result"], status="error"))
        self.assertEqual(preview.compare_platform_records(windows, broken), "invalid_evidence")

    def test_independent_oracle_and_reproduction_are_saved(self):
        record = preview.make_record()
        self.assertEqual(record["verdict"], "pass")
        self.assertEqual(record["oracle"], {"widths": {"top.u8": "8", "top.u16": "16"},
                                           "definitionCount": 1})
        self.assertIn("--output", record["reproduction"])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "run.json"
            preview.save_record(path, record)
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved, record)
            self.assertEqual(preview.verdict(saved["fixture"], saved["result"], saved["oracle"]), "pass")
            with self.assertRaises(FileExistsError):
                preview.save_record(path, {})

    def test_unexecuted_tampered_and_wrong_oracle_never_pass(self):
        record = preview.make_record()
        data, result, oracle = record["fixture"], record["result"], record["oracle"]
        self.assertEqual(preview.verdict(data, None, oracle), "not_run")
        self.assertEqual(preview.verdict(data, {}, oracle), "not_run")
        tampered = dict(result, status="error")
        self.assertEqual(preview.verdict(data, tampered, oracle), "invalid_evidence")
        wrong = dict(oracle, widths={"top.u8": "16", "top.u16": "16"})
        self.assertEqual(preview.verdict(data, result, wrong), "fail")


if __name__ == "__main__":
    unittest.main()
