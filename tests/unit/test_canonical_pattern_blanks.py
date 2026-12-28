"""Blank checkpoint text is missing evidence even when JSON types are valid."""
import json
from copy import deepcopy
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader


class CanonicalPatternBlankTest(unittest.TestCase):
    def test_whitespace_checkpoint_cannot_enter_canonical_model(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "fifo"
            shutil.copytree(ROOT / "examples/sync_fifo", project)
            path = project / ".sael/patterns/VP-FIFO-001-01.json"
            pattern = json.loads(path.read_text(encoding="utf8"))
            pattern["expected"][0].update(expected="  ", timing="\t", observables=[" "])
            path.write_text(json.dumps(pattern), encoding="utf8")
            model = model_loader.load(project)
            self.assertFalse(pattern["id"] in model.records, "blank pattern was accepted")
            self.assertTrue(any(d["ruleId"] == "VP-001" and d["entityId"] == pattern["id"]
                                for d in model.diagnostics))

    def test_each_checkpoint_text_field_requires_content(self):
        path = ROOT / "examples/sync_fifo/.sael/patterns/VP-FIFO-001-01.json"
        original = json.loads(path.read_text(encoding="utf8"))
        model_loader.validate(original)
        for field, value in (("expected", " \t"), ("timing", "\n"), ("observables", ["valid", " "])):
            with self.subTest(field=field):
                pattern = deepcopy(original)
                pattern["expected"][0][field] = value
                with self.assertRaises(ValueError):
                    model_loader.validate(pattern)
                self.assertTrue(model_loader.missing_pattern_expectation(pattern))


if __name__ == "__main__":
    unittest.main()
